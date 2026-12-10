# NetFix v1.2.1: анализ и рекомендации для LinFix

> Дата проверки: **2026-12-10**.
> Проверялся **фактический исходный код**, а не только текст анонса. В исходный код LinFix изменения не вносились; этот файл является отдельным research/review document.

## 1. Что именно проверено

### NetFix

- Репозиторий: <https://github.com/rupleide/NetFix>
- Версия: **`v1.2.1`**
- Commit: `0f6d9dd`
- Diff: `git diff v1.2.0 v1.2.1`
- Структура: **Windows WPF + C#**, `winws` / `winws2`, WinDivert, Windows service; **не портировать verbatim на LinFix**.
- Масштаб diff между `v1.2.0` и `v1.2.1`: примерно **393 файла, +45 тыс. / −25 тыс. строк**. Многое — UI, моды, игра, темы, FAQ; ниже отобрано только network / strategy / DNS / reliability / backup / diagnostics.
- Release `v1.2.1` опубликован; installer `NetFix_Setup_v1.2.1.exe`; release notes описывают крупное обновление.

### Flowseal Zapret 2

NetFix v1.2.1 добавляет выбор **Zapret 2**, но сам протокол/стратегии берёт из Flowseal:

- Репозиторий: <https://github.com/Flowseal/zapret-discord-youtube>
- Версия: **`2.0.0`**
- Основа: **bol-van `zapret2`**, Windows `winws2`; Linux-аналог LinFix — `nfqws2`.
- NetFix `Services/ZapretVersionService.cs`
- NetFix `Services/ZapretPaths.cs`
- NetFix `Services/ZapretConfigService.cs`
- NetFix `Services/ZapretYoutubeWs.cs`
- NetFix `Assets/Fallback/metadata.json`: `Zapret2.Version = 2.0.0`, `ReleaseDate = 2026-12-03`
- Embedded reserve + GitHub releases + SHA-256 + release fallback paths.

Flowseal release notes verified:

- почти все стратегии обновлены;
- для большинства стратегий **+30% успешных QUIC/TLS-соединений с `googlevideo`**;
- новые **`FAKE TLS AUTO ALT4`**;
- новая **`ALT14`**;
- отдельный режим **`YouTube WS`**;
- переход с Zapret1 на Zapret2;
- `YouTube WS` может помогать загрузке видео **ценой скорости**;
- testing `YouTubeVideoRedirect` может не отражать реальную загрузку видео;
- при отсутствии загрузки YouTube попробовать переключатель `Загрузка видео YouTube`.

**Важно:** `+30%`, `1.2.0 → 1.2.1`, наличие 30 модов и другие элементы анонса не доказывают улучшение на сети LinFix. Нужны замеры.

### LinFix

- Репозиторий: `/home/alex/LinFix`
- Commit при проверке: `28a813b`
- Основа: **Python + GTK3**, **bol-van `zapret2` / `nfqws2`**, systemd, nftables, TgWsProxy.
- Текущий runtime `nfqws2` в проверяемой системе: `github version v1.0.8`, но портирование не проверялось runtime-тестом на этом железе.
- Основные модули:
  - `src/linfix/blockcheck.py`
  - `src/linfix/applystrategy.py`
  - `src/linfix/api.py`
  - `src/linfix/dns.py`
  - `src/linfix/sitecheck.py`
  - `src/linfix/youtube.py`
  - `src/linfix/videocheck.py`
  - `src/linfix/guard.py`
  - `src/linfix/updates.py`
  - `src/linfix/github_web.py`
  - `src/linfix/helper.py`
  - `src/linfix/gtk/screens/doctor.py`
  - `src/linfix/gtk/screens/dns.py`
  - `src/linfix/gtk/screens/sitecheck.py`

---

# 2. Краткий вывод

## Что действительно есть в NetFix, но чего нет в LinFix

1. **`ALT14`.** Не один `lua-desync`, а другой набор профилей, fake-blobs, `multidisorder`, `multisplit`, `fake`, `udplen`, точек разреза, параметров для YouTube / Discord / QUIC / TCP / IPSet.
2. **`FAKE TLS AUTO ALT4`.** Более сложная `fake` + `multisplit` / `multidisorder`, `send`, `syndata`, `quic_upgrade`, `hostfakesplit`, `fakedsplit`, `send`, etc.; не один «новый алгоритм».
3. **`GooglevideoWS`.** Отдельный `googlevideo.com` profile:
   - `wssize`
   - custom Lua `wssize_compensate`
   - custom Lua `wssize_first_retry`
   - `wssize:wsize=1:scale=1`
   - retry / reset state machine
   - `ws-fake`, `ws-disorder`, `ws-disorder2`
   - disabled mode
   - `--wf-tcp-empty=1`
   - `--ipcache-hostname=1`
   - rate limits.
4. **`quic_upgrade`.** Flowseal Lua sends an extra synthetic **QUIC v2** long-header packet derived from a **QUIC v1 Initial**, padded to 1200 bytes.
5. **`circular`.** Native zapret2 per-host adaptive strategy selection; NetFix `AutoRepair` uses a simpler global switching among tested `.bat`.
6. **Opt-in automatic strategy repair.** NetFix `AutoRepair`, disabled by default; periodic checks; only tested candidates; retries; rate limiting. **LinFix has no automatic Zapret strategy switching.**
7. **Live connection analysis + per-site exclusion.** NetFix maps sockets to process, DNS/hosts, routing, VPN, Zapret match reasons; button adds domain/IP exclusion; restarts Zapret. UI verified: `Анализ соединений` shows per-app routing through **Zapret**, **TgWsProxy**, **VPN**, or **directly**.
8. **`Диагностика доступности`.** Not just per-site checks: NetFix checks **five Telegram data centers × ports 443 / 80 / 5222**, basic internet ping, **Discord voice gateway / media / UDP / ping**, **DNS spoofing**, **DPI/SNI blocking**, **throttling / media speed**, running apps, `BlockType`, verdicts, recommendations. **LinFix already has a similar `netdiag` for Telegram**; missing in LinFix are Discord voice, provider-style DPI scan, NetFix `RenderDiagReport`, and a single unified diagnostic UI, while LinFix `sitecheck` separately checks arbitrary sites. The verified limits of NetFix's own checks are listed in detail below.
9. **DNS anti-spoofing.** NetFix has `DiagnosticsEngine.CheckDnsAsync` (system vs Cloudflare `1.1.1.1`, `telegram.org`, disjoint non-empty answers, NXDOMAIN/empty cases) **and** `DnsProbeService` (`Spoofed`, **NXDOMAIN + authoritative / no authority**, random transaction id, retries, latency; `NoAnswer`, `Ok`, `Error`). **LinFix has `netdiag.check_dns`, which checks system vs DoH `1.1.1.1`, `telegram.org`, disjoint answers, empty system answers, inability to compare; no separate `NXDOMAIN + authoritative/no authority` check.**
10. **Per-service DNS checks.** `YouTube`, `Discord`, `ChatGPT`, `Gemini`; `Ok` / `Limited` / `Fails`; reachability; optional `DoH`; DNS `A`, IPv4 unusable-address checks; LinFix has broader DNS machinery but not this provider scoring.
11. **Conflict scan.** `GoodbyeDPI`, `ByeDPI`, `SpoofDPI`, `WARP`, `v2rayN`, `Happ`, `Mihomo`, `Hiddify`, `Clash`, `Amnezia`, `Outline`, `ExitLag`, `NoPing`, `WTFast`, `Neko*`, `Throne`, other `winws`, other `TgWsProxy`, etc. LinFix checks VPN/NFQUEUE state but not this full inventory.
11. **Hung test watchdog.** `SilenceLimit = 3 min`, `FirstConfigLimit = 5 min`, `OutputDrainLimit = 5 sec`, kill process tree, logs. LinFix has overall timeout + `_stop_group` + cancel + stray cleanup, but not silence/first-item watchdog.
12. **Full backup / restore.** Zapret1 + Zapret2, hosts, DNS, app settings, current strategy, version, service state; SHA-256 fingerprints; restore only changed; safety backup; rollback; `.old`; preserved lists/custom `.bat`; verify; restore previous service state.
13. **Historical Zapret version picker + rollback + pin.** Any past version; `PinnedZapretVersion`; don't remind/auto-update until explicit `Update`. LinFix helper can install explicit release if `asset_url`, SHA-256, version are passed, but high-level `update_zapret2` selects latest; no UI/version picker + rollback + pin.
14. **Release resilience.** GitHub API + Atom fallback; CDN + raw GitHub; embedded reserve; retries; SHA-256; version cache; preserved files. LinFix has `GitHubWeb`, retries, Atom fallback, SHA-256, profile preservation, SHA-256 asset checks; no embedded reserve in this helper, no pinned version.
15. **Support bundle.** NetFix single support report; combined logs (NetFix / Zapret / TgWsProxy), diagnostics, sanitized username, app status, versions, conflicts, etc. LinFix has `doctor`, `copy_report`, logs, `netdiag`, `netdiag_history`, but no single full bundle.
16. **YouTube preview self-healing.** `YtimgPinService` checks `i.ytimg.com`, tries known IPs + DoH, tests actual HTTP response start, rewrites hosts pin, reapplies hosts mods. **JPEG body itself is not verified.** Optional; not essential for LinFix DPI core.
17. **Signed revisioned DNS catalog + custom DNS lists.** ECDSA-signed remote `dns-presets.json`, `revision`, `schemaVersion`, `ai/family/adblock/fast/private/doh/unstable`, IPv4/IPv6, DoH, cache, two sources, validation. `DnsCustomListService` exports/imports custom lists (`format=netfix-dns`, name/description/primary/secondary/doh, limits, duplicate checks; no IPv6 in this custom export format).
18. **Telegram / TgWsProxy improvements.** `TgWsProxy` respects enabled setting; stop really stops; disable TLS for CF proxy in TgWsProxy; disabled proxy not launched; restart only affected components; `TgWsProxy` file drag-and-drop. LinFix has explicit `start_tgws` / `stop_tgws`, settings, no `disable TLS for CF proxy` found; file drag-drop is Windows-only anyway.
19. **Anti-cheat restart.** **Not an anti-cheat bypass.** `AntiCheatBypassService`, opt-in `AutoEacBypass`, detects newly seen anti-cheat/game process, stops Zapret + WinDivert, waits 12s, restarts current strategy. Call-of-Duty-like process names; `Ricochet` in UI, but no explicit process name `Ricochet` in source. **Not recommended for LinFix** without careful restrictions.
20. **Zapret1 vs Zapret2 choice.** NetFix can switch with backup + preserved files + restore + restart + current config. LinFix is Zapret2-first; detection knows Zapret1, but no need to add Zapret1.

---

# 3. Что LinFix уже имеет — не требует «добавления»

## Zapret / strategies

- `nfqws2`, `nfqws`, Zapret2 / Zapret detection;
- `zapret2`, `zapret` service detection;
- `nftables`, `nft`, `fwmark`, `qnum`, `user`, `pid`, `hostlists`, `hostlist_excludes`;
- `read_profiles`, `active_profile_for`; first matching profile wins;
- profiles can include `--filter-tcp`, `--filter-udp`, `--filter-l7`, `--hostlist`, `--hostlist-domains`, `--hostlist-exclude`, `--ipset`, `--ipset-exclude`, `--payload`, `--in-range`, `--out-range`, `--lua-desync`, `--new`, etc. if present in runtime config;
- `blockcheck2`;
- `SCAN_LEVELS = veryquick | quick | standard | force`;
- `domains`, `level`, `fast`, `timeout`, `repeats=2`, `PARALLEL`, `REPEATS`, `BATCH`, `PACE`;
- `FAST_SKIP`, `FAST_KEEP`, scan filtering;
- output parsers for `COVERAGE`, `REPORT`, `FOUND`, streamed results;
- scoring `success / total`, `score`, best candidate;
- `works_without_bypass`;
- `Strategy.desync` returns `lua-desync` tokens;
- `pick_strategy`, `pick_strategy_via_helper`, `verify_candidates`, `apply_strategy`, `apply_strategy_via_helper`;
- `verify_candidates`: applies top N candidates, real **256 KiB body**, `H2`, parallel probe, per-candidate `body_ok`, `body_ok_count`, `body_total`, backup + rollback;
- `applystrategy`: inserts candidate first, preserves previous profiles, backup + restore + restart; `applystrategy.applied` guaranteed rollback; `hostlist_for_test`; `build_profile_line`; `replace_profile_block`; `restore_profile_block`; restart verification;
- `apply_strategy`: config backup `.bak-linfix-apply`, replace, restart, restore + restart on failure, explicit GUI confirm, `body_ok` warning;
- `zapret.restore_config`, `zapret.save_profile`, `zapret.restore_profile`, `zapret.blockcheck`, `zapret.blockcheck_stop`, `zapret.apply_strategy`, `zapret.verify_candidates`;
- `_stop_group`, `SIGTERM` then `SIGKILL`, process group, stray `blockcheck2`, lock `/run/linfix/blockcheck.lock`, `scan_in_progress`, cancel;
- `hostlist`, `merge_hostlist_file`, user hostlist, auto hostlist, excludes where present in runtime;
- `youtube`:
  - `ALT9`: `hostfakesplit`, fake host `www.google.com`, `tcp_ts`, `repeats`, `ip_id`, `googlevideo`, etc.;
  - `ALT11`: `fake`, `multisplit`, `seqovl=681`, `tls_mod`, `tcp_ts`, `ip_id`, companion `hostfakesplit` for `googlevideo`; Flowseal-derived;
  - `off`, `alt9`, `alt11`;
  - `QUIC_DROP`: drop QUIC only for YouTube domains; emergency fallback;
  - `test_youtube_profiles`, `youtube_profile`, `youtube_quic_drop`, `videocheck`;
  - `VideoProbe`, real video download, `CHUNK_BYTES=131072`, first byte, speed, fallback GGC, `playability_status`, `pick_stream_url`, `fallback_stream_url`;
  - QUIC-drop and profile persistence across reinstall/update.

## DNS

- `system`, `custom`, known providers, custom IPv4 + IPv6;
- `protocol=plain`, `dot`, `doh`;
- `check_provider`; `test_domain`; one + arbitrary checks; A + AAAA; `mdig`;
- `system_dns_snapshot`, `system_dns_provider`, `system_dns_server_ip`, `system_dns_resolved_upstream`, `FallbackDNS`, `nameserver`, `resolvectl`, `nmcli`, `systemd-resolved`, `NetworkManager`, ifupdown, etc.;
- `mdig_custom_resolve`, `nfqws2+mdig`, per-site `ipset`, `zapret-ip`, `zapret-ip6`, `zapret-hosts`, `nfqws2 + mdig`, `apply`;
- `nfqws2 system DNS not changed`, `nfqws2_changed`, `system_dns_changed`, `mdig_changed`, `nftables_changed`, `apply_all=false`, `scope=zapret_only`, `nothing_applied`, `nothing applied`;
- `custom_last_check`, `custom_servers`, `save_custom`, checked datetime; custom servers can be saved only after real check; no silent custom→system; no silent downgrade;
- `check_provider(system)`, real current provider + IP + upstream + resolved output;
- `apply_system_dns_x`, `apply_system_dns_x_rollback`, explicit confirm, full backup before change, restore on error, verify, rollback, honest `system_dns_now`, `verified_x`, `message`, `mechanism_applied`, `FallbackDNS=`, `ignore-auto-dns`, `DNS=X`, `~.`, `DNSStubListener`, `reload`, `nmcli`, `resolvectl`, `systemd-resolved`, `ifupdown`, `dhcpcd`, `netplan`, `resolvconf`, etc.;
- `sitecheck`, per-domain diagnostic; `check_site`; `_https_fetch`; `_path_mtu`; `_interface_mtu`; `mtufix`; `add_to_hostlist` / `remove_from_hostlist`;
- `sitecheck` says per-site `nfqws2 + mdig` can handle domains if current strategy breaks TLS.

## Backups / restore / updates

- `util.backup_file`, atomic writes, restore;
- backups around `merge_hostlist`, `merge_hostlist_file`, `set_blockcheck_domains`, `tgws.update_config`, `tgws` config changes, `merge`, `applystrategy`, `apply_system_dns_x`, `apply_system_dns_x_rollback`, LinFix `save_profile` / `restore_profile`, etc.;
- `zapret.save_profile` / `restore_profile`: `/var/lib/linfix/zapret-profile`; preserve `config`, `ipset/linfix-cf-hosts.txt`, `ipset/zapret-hosts-rut.txt`, LinFix profiles, domains; reapply `youtube`;
- `_update_zapret_from_release`: download, SHA-256 verify if provided, safe `tarfile(..., filter="data")`, stop service if active, copy `ARCHIVE_COPY`, `install_bin.sh`, restart, verify active, recorded version; can accept `asset`, `asset_url`, `asset_sha256`, `zapret_version`; currently `api.update_zapret2` wraps saving/restoring profile;
- `_update_zapret_sources`, retry, version checking, `ZAPRET_VERSION_FILE`, `ZAPRET_RELEASE_ASSET`, `ZAPRET_REPO`, `remote` asset + SHA-256, `ZAPRET_VERSION_FILE`, `profile` restore, `check_updates`, `update_zapret2`, `install_zapret2`;
- `GitHubWeb`: `latest_tag`, `release_assets`, `expanded_assets`, `releases/latest`, `releases.atom`, `_open` retries, HTML parsing, name / URL / SHA-256 / size; `GitHubAvailabilityChecker` not separately needed here;
- `GitHub Web fallback` to Atom; not a claim of CDN + reserve component in `_update_zapret_from_release`.

## Diagnostic / watchdog / operation

- `doctor`: OS, nfqueue, Zapret service/process/nft, nft tables, DNS, routes, VPN, IPv6 blackholes, TgWsProxy, H2, updates, video checks, etc.; `PASS` / `WARN` / `FAIL`; hints; JSON; copy report;
- `netdiag`, `netdiag_history`, `netstate`, `cfprofile`, `cfmemory`, `proxyprobe`, `profile`, `state`;
- `guard`: reads only new lines; `CF proxy failed`, H2 stalls; `standard` watchdog restarts **TgWsProxy** only; per-network memory; H2→WS-CF fallback; CF-domain memory; check remembered; `remember`, `recall`, `order_domains`, `record_failure`, `cfmemory`; IPv6 cleanup with checks; not automatic Zapret strategy change;
- `app.do_activate` starts autostarted TgWsProxy / Zapret only if systemd enabled; separate `set_zapret2_autostart`; **disabled services are not started** by LinFix start scripts;
- `stop_zapret`, `start_zapret`, `restart_zapret`, `stop_tgws`, `start_tgws`, `restart_tgws`, `stop_all`, `restart_all` if exposed via app / tray paths;
- `blockcheck_stop`, `_stop_group`, `kill`, `cancel`, `lock`, `restore`;
- `logs`, `ServiceDebugLog` analog = LinFix `logs`, `state`, `event`, `netdiag_history`, `blockcheck.output`; secrets policy in README/docs `no secrets`, `no raw DNS`, etc.

---

# 4. Реальные алгоритмы в NetFix / Flowseal Zapret2

## 4.1. `ALT14`

File: `general (ALT14).bat`.

### Profiles

- `Domain Quic`
  - UDP 443
  - `payload=quic_initial`
  - `fake:blob=quic_google2`
  - `fake:blob=quic_google3`
  - `udplen:increment=32:min=1200:max=1300`
- `Discord Voice`
  - `fake`, `multidisorder`, `ACTIVE_DISCORD`, etc.
- `Discord Media`
  - `fake:blob=fake_default_tls`
  - `tls_mod=rnd,dupsid,sni=www.google.com`
  - `multidisorder`
- `Youtube`
  - `filter-tcp=443`
  - `hostlist-domains` Google/YouTube
  - `fake:blob=zero4`
  - `fake:blob=fake_default_tls`
  - `multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero`
  - plus `multidisorder` variant `pos=1,midsld`
- `Domain TLS`
  - `fake`
  - `multidisorder`
  - `stun2`, `tls_sochi_park`
- `IP Quic`, `IP TLS`
- `GameFilter TCP` / `GameFilter UDP`, out-range `n4`, payload variants.

### Strategy-relevant options

```text
multidisorder
multisplit
fake
udplen
send
syndata
hostfakesplit
fakedsplit
ip_id
tcp_seq
tcp_ack
tcp_ts
tcp_ts_up
tls_mod=rnd,dupsid,sni=...
seqovl
seqovl_pattern
payload=all
payload=tls_client_hello,http_req
out-range
in-range
```

**Port conclusion:** LinFix supports many verbs, but `ALT14` must be ported as a **multi-profile strategy**, not inserted as one `multidisorder`. Reuse `applystrategy.replace_profile_block`, `restart`, backup/restore only after converting Flowseal `.bat`, `BIN`, `LISTS`, `LUA`, `GameFilter`, `templates`, `imports`, Windows `start`, CRLF, paths, blobs, hostlists to Linux `nfqws2`.

---

## 4.2. `FAKE TLS AUTO ALT4`

File: `general (FAKE TLS AUTO ALT4).bat`.

Verified `lua-desync` verbs include:

```text
fake
multisplit
multidisorder
send
syndata
quic_upgrade
hostfakesplit
fakedsplit
udplen
...
```

Examples:

```text
multisplit:pos=sld,sld+3,endhost-1:seqovl=600:seqovl_pattern=tls_google3
multidisorder:pos=1,midsld
fake:blob=fake_default_tls:tls_mod=rnd,dupsid,sni=www.google.com...
send:repeats=1:dir=out:ip_id=zero
syndata
quic_upgrade
```

**Relevant test:** compare current LinFix `ALT9`, `ALT11`, current generated strategies, `ALT14`, `FAKE TLS AUTO ALT4`; test not only `blockcheck2` headers, but **real body, media, video, no hangs, no regression**.

---

## 4.3. `YouTube WS` / `GooglevideoWS`

Sources: Flowseal `service.bat`, `:youtube_ws_status`, `:youtube_ws_mode`, `:save_youtube_ws_settings`; NetFix `ZapretYoutubeWs`, `MainWindow.YoutubeWsHint`, `ZapretConfigService`.

### Separate profile

```text
--name=GooglevideoWS
--filter-tcp=443
--hostlist-domains=googlevideo.com
--payload=all
--in-range=-s1
--lua-desync=wssize_first_retry
--lua-desync=wssize_compensate
--in-range=x
--lua-desync=wssize:wsize=1:scale=1
--payload=tls_client_hello
...
--new
```

### Required Lua

```text
lua/wssize-compensate.lua
lua/wssize-retry.lua
```

`wssize-compensate.lua`, `wssize-retry.lua`, `quic-upgrade.lua`, `blobs.lua`, `zapret-lib.lua`, `zapret-antidpi.lua` are Flowseal-supplied; not all are in stock LinFix.

### `wssize`

Installed zapret2 has `wssize`. Relevant args:

```text
wsize
scale
forced_cutoff
direction
payload
```

`wssize:wsize=1:scale=1` reduces advertised TCP window / scaling for this profile; `scale` can only be reduced; `forced_cutoff` can keep it active indefinitely (`forced_cutoff=no`).

### `wssize_compensate`

Custom Flowseal Lua. Source verified:

```lua
multiplier = 2 ^ (shift - 1)
```

- reads TCP `SCALE` option;
- tracks SYN / SYN-ACK;
- distinguishes `shift == nil`, `shift <= 1`, signed TCP `MD5`, `AO`;
- `instance_cutoff_shim(...)`;
- adjusts `th_win`;
- caps `window <= 65535`;
- avoids `th_win == 0`, `th_win == 65535`, invalid packets, SYN/FIN/RST flags, retransmissions, etc.

### `wssize_first_retry`

Custom Flowseal Lua retry state machine:

```text
state.syn_seen
state.reset_sent
state.reset_sent_at
state.failed
state.past_cutoff
```

- target `tls_client_hello` on TCP `ACK` with payload;
- require `b_ipcache_hostname`, track hostname, `track.pos.server.tcp.seq0`, no MD5/AO;
- send reverse `RST` + `RST+ACK`, padded cleared payload/options;
- `rawsend_dissect(...)`, `rawsend_opts_base(...)`, `dis_reverse`, `deepcopy`;
- `execution_plan_cancel(ctx)`, `VERDICT_DROP`;
- retry original first TLS attempt;
- `reset_limit = 8`, `reset_period = 10`, `destination_limit = 256`;
- key = remote IP length + remote IP + destination port + hostname;
- reset allowed if destination + port budget and hostname present;
- `reset_sent_at` 2-second timeout; then `failed`;
- instance cutoff after retry outcome.

### `ws-fake`

```text
fake:blob=gz:tcp_seq=-10000:tcp_ack=-66000:ip_id=zero:repeats=5
multidisorder:pos=1,midsld:ip_id=zero
--blob=gz:0x00000000
```

### `ws-disorder`

```text
multidisorder:pos=1,midsld-1:ip_id=zero
```

### `ws-disorder2`

```text
multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero
```

### Recommendation

Add **optional `GooglevideoWS`**, initially `ws-disorder`; compare `ws-disorder2`, `ws-fake`, disabled. Verify **actual video starts + downloads + speed**, not just site check. Because upstream says speed may suffer. Keep `QUIC drop` as a separate explicit emergency mode; test interactions. Nothing applied by default.

---

## 4.4. `quic_upgrade`

Source: Flowseal `lua/quic-upgrade.lua`, used by `FAKE TLS AUTO ALT4`.

### What it does

Only `desync.outgoing`, only `replay_first`, only UDP QUIC Initial v1:

```text
QUIC v1 version bytes = 00 00 00 01
```

Synthesize an **extra QUIC v2 long-header packet**:

```text
quic_v2_long_header = d0 6b3343cf
version = QUIC v2
original DCID length + DCID
original SCID length + SCID
padding to 1200 bytes
```

Validation:

```text
payload length
dcid_length = payload[6]
scid_length
header_end
dcid_length >= 8, <= 20
scid_length <= 20
header_end within payload
```

Send with `rawsend_payload_segmented`. It does **not** merely rename QUIC v1 to v2; it emits an additional packet.

### LinFix

No `quic_upgrade`. Worth testing separately. Check `lua_compat_ver`, Lua runtime, packet logs, whether v2 attempt + original v1 coexistence improves or hurts, whether servers respond, whether rate/packet duplication has side effects.

---

## 4.5. `udplen`

Installed zapret2 `udplen`, used inside `ALT14`, `FAKE TLS AUTO`, `FAKE TLS AUTO ALT4`, etc.

Source verified in `/opt/zapret2/lua/zapret-antidpi.lua`. `ALT14` uses:

```text
udplen:increment=32:min=1200:max=1300
```

Only applies to suitable UDP payload; test QUIC because padding / length changes can help or harm server handling.

---

## 4.6. `circular`: native per-host adaptive switching

Source: `/opt/zapret2/lua/zapret-auto.lua`, installed zapret2. NetFix has simpler external auto repair, but zapret2 already has this mechanism.

### Profile shape

```text
--lua-desync=circular:...
--lua-desync=fake...:strategy=1
--lua-desync=multidisorder...:strategy=2
--lua-desync=multisplit...:strategy=3
```

Rules:

- `strategy=N`, N starts at 1, no gaps;
- `final=N` optional;
- per-host records `automate_host_record`, `automate_conn_record`;
- `hrec.nstrategy`, `hrec.ctstrategy`, `hrec.final`, `hrec.failure_counter`, `hrec.failure_time_last`, `hrec.failure`, `hrec.syn_seen`, etc.;
- `standard_hostkey` supports `nld`, `reqhost`, `hostkey`;
- `key`, `hostkey`, `fails`, `maxtime`, reset, `inseq`, `retrans`, `maxseq`, `udp_in`, `udp_out`, `no_rst`, `no_http_redirect`, etc.;
- current strategy number can rotate to `(nstrategy % ctstrategy) + 1`;
- on `final`, no more rotation;
- `orchestrate`, `plan_instance_pop`, `plan_instance_execute`, `apply_execution_plan`, `instance_cutoff`, `instance_cutoff_shim`, `execution_plan_cancel`, `repeater`, `condition`, `stopif`, `iff`, etc.

### Failure detection

`standard_failure_detector` can detect:

- incoming RST;
- DPI HTTP `302` / `307` redirects (`is_dpi_redirect`, dissect NLD-2, compare host / IP);
- outgoing retransmissions;
- optional reset to break long wait;
- UDP insufficient incoming vs outgoing.

### Success detection

`standard_success_detector` can reset failure counters when:

- enough TCP data flows;
- incoming data passes `inseq`;
- outgoing data passes `maxseq`;
- UDP incoming count passes `udp_in`.

### LinFix recommendation

Use `circular` **test-only** first. It can reduce global rewrites. But packet-level detectors are weaker than checking whether HTTPS/video actually works; for LinFix requirements, external `SiteProbe`-style checks or a custom detector may be needed. Do not enable silently.

---

## NetFix `Диагностика доступности`

Sources verified: `MainWindow.Network.MainWindow.Diagnostics`, `MainWindow.xaml`, `Services.DiagnosticsEngine`, `Models.DiagModels`, `Services.DnsProbeService`, `Services.SiteProbe`, `Services.ProxyProbe` in LinFix for comparison.

### UI

- Tile **`Диагностика доступности`**:
  - `DiagTilesHost`, `DiagCardAvailability_Click`, `ShowDiagScreen(DiagAvailabilityScreen)`, `DiagRunBtn_Click`;
  - description: **«Проверит, что блокирует провайдер: серверы Telegram, голос Discord, DNS и DPI. Около минуты.»**;
  - XAML short title: **Telegram, Discord, DNS и DPI**;
  - intro `BuildDiagIntro`, `DiagCheckCard`.
- Separate tile **`Анализ соединений`**, **not** a synonym for `Диагностика доступности`:
  - `StartConnectionAnalysis`, `StopConnectionAnalysis`, `RenderConnApp`, `RenderConnSystem`, `ConnDetails`, `ConnExcludeButton`;
  - verified UI description: **«Показывает в реальном времени, через что идёт трафик каждого приложения: Zapret, TgWsProxy, VPN или напрямую.»**;
  - traffic source tags: `Zapret`, `TgWsProxy`, `Hosts`, VPN / direct; process, DNS, route, packet match details as verified above.
- What will check:
  - **Telegram** data centers;
  - **Discord voice** gateway + media + UDP;
  - **DNS** non-spoofing;
  - **DPI + slowdown**;
  - plus basic internet, media throttle, Discord ping, app status, classification and recommendations.

### `RunFullDiagnosticsAsync`

Order verified:

```text
CheckAppStatus
→ CheckTelegramDcsAsync
→ CheckPingAsync
→ CheckDnsAsync
→ CheckDpiAsync
→ CheckMediaThrottleAsync
→ CheckDiscordUdpAsync
→ CheckDiscordPingAsync
→ ClassifyBlocks
→ MakeRecommendations
```

Progress milestones `0.00 → 1.00`; output `DiagReport`. `RenderDiagReport` shows `HumanVerdict`, `DiscordVerdict`, app status, Telegram DC tables, a Telegram media note, `DiagVerdictRow`, `DiagServerTile`, `DiagAppRow`. `DiagReport.BlockTypes`, `DnsResult`, `DpiResult`, `MediaResult`, `UdpResult`, `DiscordPing`, `Recommendations` are **populated**, but this `RenderDiagReport` does **not** print every field; in particular it does not render raw `DnsResult`, `DpiResult`, `BlockTypes`, or `Recommendations`. `FinishDiagRun`, `SoundService`, `_discord` status. `DiagResults`, `DiagProg`, `DiagProgLbl`, `DiagRunBtn`, `DiagRunBtnText`.

### Telegram `DcResult`

**Five** `TelegramDcs`, exactly matching LinFix `netdiag.TELEGRAM_DCS`:

```text
DC1 149.154.175.50
DC2 149.154.167.51
DC3 149.154.175.100
DC4 149.154.167.91
DC5 91.108.56.130
```

**Three ports per DC:** `443`, `80`, `5222`.
**15 independent `TcpConnectAsync` checks in parallel**; `Interlocked`; timeout **4s**. Output per `DcId`, `Ip`, `Port`, `Ok`, `LatencyMs`, `Error`. `DcResult.LatencyColor` uses `<=100` green, `<=200` yellow, otherwise red. `OrderBy(DcId).ThenBy(Port)`. Rendering groups by DC. If `TgWsProxyRunning`, render note that direct checks can fail because traffic is routed through TgWsProxy.

### Basic internet ping

- `PingHosts = 1.1.1.1`, `8.8.8.8`, `77.88.8.8`.
- `CheckPingAsync`, `PingOnceAsync`, `System.Net.NetworkInformation.Ping`.
- timeout **2s per attempt**.
- one ping per host; `PacketLoss` is `0` on success / `100` on failure, **not measured loss percentage over multiple packets**.
- output `Host`, `Ok`, `LatencyMs`, `PacketLoss`, `Error`.
- checks `IPStatus.Success`.

### DNS

`CheckDnsAsync(domain="telegram.org")`. Raw query, random `txId`, `BuildDnsQuery`, `ParseDnsResponse`, **A records**. `DnsResolveAsync(domain)` uses `Dns.GetHostEntryAsync`; `DnsResolveAsync(domain, server="1.1.1.1")` sends raw DNS to **`1.1.1.1:53`**, not proven DoH in this method. NetFix `DnsServiceCheckService.QueryDohAsync` separately checks DoH for per-service checks; do not conflate.

`Spoofed` logic in **this** diagnostic:

```text
system nonempty + `DohIps` nonempty + intersection empty → Spoofed
system empty → `Spoofed`; NetFix `CheckDnsAsync` does not set `Error` in that branch; LinFix `check_dns` separately records `Error`.
system nonempty + `DohIps` empty → `Error="1.1.1.1 недоступен"`; `Spoofed` not set
```

A separate `DnsProbeService`, used by `DnsServiceCheckService`, checks provider response `RCODE`, `authoritative`, `authority`, NXDOMAIN, etc. See `DnsProbeService` section. NetFix has **two related but distinct DNS spoof checks**, not only `DnsProbeService`.

### DPI / SNI

```text
targetIp = 149.154.167.51
SniTelegram = TlsHandshakeAsync(targetIp, "telegram.org", timeout=5)
SniNeutral  = TlsHandshakeAsync(targetIp, "example.com", timeout=5)
```

`TlsHandshakeAsync`:

- TCP connect timeout 4s inside helper; `timeoutSec=5` passed;
- `SslStream`, `TargetHost=sni`;
- **certificate validation always returns true**; `RemoteCertificateValidationCallback` always true; this checks DPI, not certificate correctness;
- `ok` / `timeout` / `rst` / `error:...`;
- `rst` recognizes `connection reset`, `forcibly closed`, `eof` in exception text.

`DpiDetected`:

```text
(SniTelegram == rst || SniTelegram == timeout)
&& SniNeutral != rst
```

If neutral SNI also times out, `DpiDetected` remains false. `SniNeutral != rst`, not `SniNeutral == ok`. The neutral test uses `example.com`, not “blank SNI”. It does not prove which SNI was inspected; it is a provider heuristic.

### Media throttling

URLs:

```text
https://cdn1.telegram.org/file/811140210/1/iQITMsUeOrg/0c6eeff1e0b33e29c0
https://cdn4.telegram.org/file/811140210/1/iQITMsUeOrg/0c6eeff1e0b33e29c0
https://web.telegram.org/a/runtime.js
```

- `CheckMediaThrottleAsync`, `HttpClient`, `GetByteArrayAsync`, **12s**;
- user agent `Mozilla/5.0 ... AppleWebKit/537.36`;
- skip payload `<5 KiB`;
- `SpeedKbps`, `Throttled`, `Error`, `MediaThrottleResult.SlowThreshold = 200.0` kbit/s;
- `Throttled` if speed `<200`; rendered norm `>200`; user announcement says “normal > 200 kbps”, but `SpeedKbps`, not kB/s;
- choose first successful URL; on exception record `Error`, try next; no speed result if nothing `>=5 KiB`.
- **NetFix media test downloads full response into memory**, not a bounded stream; LinFix `check_media` reads only `512 KiB`, but also uses `urllib.request`, not `httpx`; exact NetFix `MediaThrottleResult` has no `Read` cap in `GetByteArrayAsync`.

### Discord

- `DiscordHost = 162.159.130.234`.
- `DiscordPingHosts`:
```text
Gateway 162.159.130.234
Media   162.159.129.235
API     162.159.128.233
```
- `CheckDiscordPingAsync`, `TcpConnectAsync(ip, 443, timeout=4)`, output `DiscordPingResult`.
- `DiscordUdpPorts = 50000..50010`, but `CheckDiscordUdpAsync` uses **`DiscordUdpPorts.Take(5)` = 50000..50004**, not all eleven.
- `UdpProbeAsync`, send `byte[4]`, **2s**; `OpenPorts`; `Blocked = openPorts.Count == 0`.
- `OpenPorts` treats **any received UDP response or `ConnectionReset` as open**; no Discord handshake / RTP / voice validation.
- `CheckDiscordUdpAsync`, `CheckDiscordPingAsync`, `DiscordVerdict`, `UdpResult`.
- actual Discord voice can still fail because UDP test is shallow.

### App status

`CheckAppStatus`, `AppStatus`, `AppSignatures`, `ZapretWorkerNames`; checks running processes case-insensitively. Verified names:
```text
Telegram, Ayugram, Aygram, Kotatogram, 64Gram, Unigram
Discord
GoodbyeDPI
WARP-SVC, WARP-CLI, Cloudflare WARP
TgWsProxy, Tg-Ws-Proxy, TgWsProxy, Tg_Ws_Proxy, Flowseal
winws, winws2
```
Matching applies `Contains`, not only exact executable names; process name `warp-svc` checks `Match("warp")`, which scans `warp-svc`, `warp-cli`, `cloudflare warp`, not bare `warp`; WARP adapter detection in `ConflictDetector` separately checks `warp`. App process key `goodbyedpi`, `warp`, `tgwsproxy`. `Telegram`, `Discord`, `Zapret`, `TgWsProxy`, `GoodbyeDPI`, `Warp`, `TgWsProxy` output.

### `BlockType`

```text
None
Throttling
IpBlock
SniBlock
DnsSpoof
MediaThrottle
```

### `ClassifyBlocks`

```text
DnsSpoof   if DnsResult.Spoofed
SniBlock   if DpiResult.DpiDetected
IpBlock    if no DC OK + some ping OK + no SniBlock
Throttling if enough DC + ping OK + avg latency heuristics:
             avgDc > 250
             || (avgDc > 150 && avgDc > avgPing * 3)
MediaThrottle if MediaResult.Throttled
```

### `MakeRecommendations`

Verified categories:
- `MediaThrottle`: speed + slow threshold; suggestions switch Wi-Fi ↔ mobile, MTProto proxy, Zapret; recommended links in source; **not blindly copy external insecure `GoodbyeDPI` commands**;
- `SniBlock`: SNI blocking; Zapret / GoodbyeDPI / VLESS Reality / uTLS `chrome`, etc.;
- `IpBlock`: MTProto / Tor / WARP suggestions; LinFix should map only to verified LinFix `TgWsProxy`, Zapret, VPN, explicit user choice;
- `Throttling`: Hysteria2 / Shadowsocks / TUIC recommendations in source; not evidence LinFix supports those;
- `DnsSpoof`: encrypted DNS; LinFix `apply_system_dns_x`, `check_provider`, `mdig`, explicit confirmation + rollback;
- `UdpResult`: Discord voice suggestions;
- Telegram `MediaThrottle` note about file sending vs photos/videos/stickers; LinFix `videocheck`, `proxyprobe`, `guard`, etc. can verify what LinFix actually supports.

### `HumanVerdict`

Telegram verdicts:
```text
TgWsProxy active
no internet
SniBlock + bypass / no bypass
IpBlock + bypass / no bypass
MediaThrottle + bypass / no bypass
>= half DC OK
ambiguous
```
Discord verdict:
```text
UdpResult.Blocked + bypass / no bypass
else Discord OK
```

### LinFix `netdiag`

LinFix already has **`src/linfix/netdiag.py`, `netdiag_history.py`, `api.get_doctor_report`, `DoctorScreen.run_network_diagnostics`, `GTK Diagnostic screen`, `CLI`, `doctor`, `sitecheck`, `proxyprobe`, `videocheck`, `mtufix`.** It checks:
```text
TELEGRAM_DCS
TELEGRAM_PORTS = 443,80,5222
PING_HOSTS
check_dc in parallel max_workers=15
check_ping
check_dns(domain="telegram.org") system + DoH 1.1.1.1
check_media = one Telegram URL web.telegram.org/a/runtime.js, read up to 512 KiB, speed kbps, SLOW_MEDIA_KBPS=200
check_proxy = MTProto through local TgWsProxy
classify
verdict
recommendations
```
It intentionally says per-site SNI / IP diagnosis belongs in `sitecheck`. It has `netdiag` statuses `none`, `ip`, `throttle`, `dns`, `media`, `no_internet`, and output `NetReport`; history. `sitecheck` independently checks `dns`, `ip_block`, `tls_ip`, `sni`, `ok`, `slow`, `http_only`, `desync`, `pmtu`, SNI vs foreign SNI, HTTPS download, PMTU. **So don't list LinFix `Diagnostic availability` as absent.** What LinFix lacks is NetFix's **Discord voice + full `DpiResult` + app-status + rendered unified report**, not basic `Telegram + DNS + media + DPI per-site` diagnostic.

### What to consider adding to LinFix

- `Discord voice` diagnostic: gateway/API/media TCP + restricted UDP; state clearly shallow vs verified voice.
- `DpiResult` + `SniBlock`, `telegram.org` vs `example.com`, `rst` / `timeout`, real + foreign SNI, no cert validation.
- `nxdomain_spoofed`, `RCODE`, `authoritative`, `authority`, random `.invalid`, known-existing + NXDOMAIN controls, A + AAAA separation, compare system + trusted reference, don't misclassify intentional filtering.
- `SiteProbe` concurrent checks + `DnsServiceCheckService`, `Ok/Limited/Fails`, `ChatGPT`, `Gemini`, `YouTube`, `Discord`, `Telegram`.
- `Support bundle`, `Conflict scan`, `netdiag` + `sitecheck` + `doctor` + logs + `check_provider`, redaction.

---

# 5. NetFix `AutoRepair` algorithm

Source: `MainWindow.Network.MainWindow.SiteCheck`.

## Settings

```text
AutoRepair = false
MaxPerformance = false
EnableZapret = true
```

## Timers

```text
RepairNormalInterval  = 3 minutes
RepairRecheckInterval = 40 seconds
RepairWindow          = 1 hour
MaxRepairsPerWindow   = 3
FailuresBeforeRepair  = 2
RepairCheckAfter      = 6 seconds
```

## Site checks

Parallel `SiteProbe.Core`:

```text
Discord   https://discord.com
Telegram  https://web.telegram.org
YouTube   https://www.youtube.com
```

`SiteProbe.ProbeAllAsync`, `ConnectTimeout=5s`, `Timeout=8s`, `PooledConnectionLifetime=30s`, no auto redirect; `AllowAutoRedirect=false`. **Success = response headers received**, not full page / video / correct status. NetFix `SiteProbe` does not check HTTP 200 vs 403/500 in `ProbeAsync`. Separate `SiteCheckWindow` / `DiagnosticsEngine.CheckInternetAsync` exists.

## Flow

1. Check `CanRepairNow`.
2. `SiteProbe.Core`.
3. Build `_repairBaseline` from sites that were working.
4. `broken` = baseline sites currently `!Ok`.
5. Reset counters if no `broken`.
6. `DiagnosticsEngine.CheckInternetAsync`.
7. Increment `_repairFailures`.
8. If `< FailuresBeforeRepair`, shorten timer to `RepairRecheckInterval`.
9. `TryRepairWithNextStrategyAsync(broken)`.
10. Prune `_repairAttempts` older than `RepairWindow`.
11. Require `_repairAttempts.Count < MaxRepairsPerWindow`.
12. `cache = ZapretConfigService.LoadCache()`.
13. `current = cache.CurrentConfig`.
14. `next = cache.GetSelectableConfigs().FirstOrDefault(c => c.Name != current && !_repairTried.Contains(c.Name))`.
15. Require next tested/selectable config.
16. Log `_repairAttempts`, `_repairTried`, `AppendLog`.
17. `ZapretConfigService.ApplyConfigAsync(settings.ZapretPath, next.Name)`.
18. Save `CurrentConfig`.
19. `UpdateStrategyCard`.
20. Delay 6s.
21. Recheck only `broken`.
22. If all `broken` now `Ok`, clear `_repairTried`, reset.
23. Otherwise schedule next attempt; after rate limit or no candidates, log manual recovery.

## What NetFix v1.2.1 does **not** guarantee

- no automatic full backup creation in `TryRepairWithNextStrategyAsync`;
- no restore of original strategy if all candidates fail;
- no restore original if `ApplyConfigAsync` fails after a prior attempt;
- no checking that baseline sites remain `Ok`;
- no checking full response body / real video;
- no silent changes — it *is* silent only in sense it doesn't ask per-attempt confirmation if user opted in; it logs;
- `AutoRepair` default `false`.

## Recommended LinFix improvement

```text
opt-in auto_repair
→ check conflicts
→ snapshot current config + current strategy + DNS/hostlist if touched
→ baseline broken + baseline working
→ only verified strategies
→ for candidate in candidates (max N per window):
      apply with backup
      recheck broken + verify baseline not regressed
      check full page/body / YouTube if relevant
      if better: keep + log
      else restore previous candidate / continue
→ if no improvement: restore original + restart + verify
→ rate-limit + cooldown + per-host results + logs + user notification
```

Respect LinFix invariants: **nothing applied by default; explicit confirmation for one-shot apply; automatic mode only if user explicitly enables it; backup + rollback; no silent; honest `nfqws2_changed`, `system_dns_changed`, `nftables_changed`, etc.**

---

# 6. Connection analysis + per-site exclusion

## NetFix `ZapretTrafficMatcher`

Inputs: `protocol`, `remoteIp`, `remotePort`, `domain`, `zapretDir`, `strategyFile`. Outputs `Handled`, `Reason`.

Checks:

- TCP vs UDP ports;
- `PortSet` ranges;
- `GameFilterTCP`, `GameFilterUDP`;
- `--wf-tcp`, `--wf-udp` in regex; Flowseal `--wf-tcp-out` / `--wf-udp-out` are not matched, defaults remain; verified discrepancy;
- excluded domains, suffix matching;
- excluded IPs / CIDR; IPv4 + IPv6; IPv4-mapped IPv6; longest-prefix buckets;
- IPSet `none`, `loaded`, `any`; LinFix calls this concept `apply_all=false`, but NetFix checks `IPSetMode.Any`;
- hostlist + list-google + list-general + user lists + excludes + ipset + ipset-exclude + ipset-user;
- `discord.media`;
- cache invalidation + reload check 20s + signature;
- known reason strings.

## NetFix `ConnectionAnalysisService`

Per socket adds:

```text
PID / process / executable
remote + local IP / ports / protocol / state
DNS domain + source + hosts + DNS-mapped IP
routing adapter / gateway / type / VPN
direct vs proxy vs TgWsProxy vs local
Zapret match + reason + current config
traffic totals + smoothed speed
```

Sources include `DnsEtwMonitor`, `/etc/hosts` analog in Windows `hosts`, process table, `NetworkInterface`, routing APIs, `DnsManager`, `TgWsProxy`. On Linux use `ss`, `/proc`, `nft`, `tcpdump`, `eBPF`, `resolvectl`, `systemd-resolved`, `nmcli`, `ip route`, `ip neigh`, `dnsmasq`, etc.

## Per-site exclusion

`ConnExcludeButton`:

- `www.` strip;
- domain if known; remote IP if not;
- `lists/list-exclude-user.txt` for domain;
- `lists/ipset-exclude-user.txt` for IP;
- restart Zapret if running; otherwise apply at next start;
- backup in LinFix should be added before editing.

## LinFix current

- `sitecheck` can check a domain;
- `_in_zapret_hostlist`, `hostlist_paths`, `active_profile_for`, `nft`, `mdig`, `check_site`, `_https_fetch`, `_resolve`, `_tcp_ok`, `_tls_handshake`, `_http_ok`;
- `add_to_hostlist`, `remove_from_hostlist`, `merge_hostlist_file`, `merge_hostlist`, `remove`, `add`, `edit`, `view`;
- per-site `nfqws2 + mdig`, `apply`, `dry-run`, `ipset`, `hostlist`;
- no live per-socket match + per-site exclusion button; no `list-exclude-user` support found in LinFix source;
- no Linux DNS mapping via ETW; recommend `ss` + `/proc` + `nft` + resolver logs + `tcpdump` + `eBPF`.

---

# 7. DNS details

## `DnsProbeService`

Raw DNS query construction, random `txId`, `www.youtube.com`, type A, port 53, timeout, retries.

```text
Ok       rcode=0 + answers>0
Spoofed  rcode=3 NXDOMAIN + (authoritative || authority==0)
NoAnswer timeout / socket error
Error    malformed / unexpected response / txid mismatch
```

`Spoofed` message: provider replaces answers for this DNS. Additional recommendation: test random `.invalid`, known-existing domains, NXDOMAIN controls, compare system + reference resolver; don't mistake intentional filtering for spoofing.

**LinFix:** `check_provider`, raw plain DNS `_send_plain_dns`, `mdig`, `mdig_custom_resolve`, A/AAAA, `system_resolve_hostname`, `_extract_addresses`, `nxdomain` not separately classified; `ok=false`, `error=provider returned no valid A/AAAA`, `ok=false` + `error`, etc. No `Spoofed` verdict. Add explicit statuses.

## `DnsServiceCheckService`

- `RCode=3` domain not found;
- no addresses;
- `IsUnusableAddress`: `0`, `10`, `127`, `192.168`, `172.16-31`, `169.254`; IPv4 only;
- `QueryUdpAsync`, `QueryDohAsync`, `ParseAnswer`, `SkipName`, `ResolveAsync`, `OpenAsync`;
- `Secondary`, `DohTemplate`;
- output `DnsCheckReport`, `DnsServiceResult`, `DnsProbeResult`, `DnsServiceLevel`;
- `Ok`, `Limited`, `Fails`;
- HTTP `<400` = Works; `403`, `429`, `451` = Limited; `RCode=3` / no address / unusable address / timeout / wrong status = Fails;
- test `GET https://host/`, no redirect, read headers only; doesn't check body; `Content-Type`, JPEG, actual service content not checked;
- separate `DnsProbeService` checks provider; `DnsServiceCheckService` checks provider + per-service results.

## `DnsCatalogService`

- `PUBLIC_KEY`; ECDSA P-256; `SHA256`; RFC3279 DER;
- `payload`, `signature`, `revision`, `schemaVersion`, `presets`;
- `MAX_BYTES=65_536`, `MAX_PRESETS=40`, name/description limits;
- `SCHEMA_VERSION=1`;
- `Revision`, `Revision > known`, `Revision < known`; no downgrade;
- `CachePath`; `CheckInterval=24h`; `ReleaseCacheTtl` in NetFix `ZapretVersionService` is separate;
- sources CDN + raw GitHub; `RequestTimeout=8s`; fallback source; stream read cap; `UserAgent`;
- `AllowedTags`: `ai`, `family`, `adblock`, `fast`, `private`, `doh`, `unstable`;
- `ai` marks DNS helpful for AI services;
- `DnsPreset`: `primary`, `secondary`, `primary6`, `secondary6`, `doh`, `name`, `description`;
- `DnsCatalogService.BuiltIn`; currently Quad9, AdGuard, Yandex, Cloudflare, Google; updated catalog replaces if valid;
- `GeoHide + hosts mod` conflict warning in NetFix; LinFix has `GeoHide` provider but no conflict check with hosts mods.

## `DnsCustomListService`

Format:

```json
{
  "format": "netfix-dns",
  "version": 1,
  "servers": [
    {
      "name": "...",
      "description": "...",
      "primary": "IPv4",
      "secondary": "IPv4 or empty",
      "doh": "https://..."
    }
  ]
}
```

- max file size, max 40, duplicates, `Added` / `Skipped` / `Error`;
- `name`, `description`, `primary`, `secondary`, `doh`;
- `DnsCatalogService.IsIpAddress`, `IsIpv6Address`, `IsValidDohTemplate`, `IsSafeText`;
- custom list changes list only; no system DNS change;
- custom IPv6 supported by LinFix `CUSTOM_PROVIDER`, but not in NetFix custom export fields shown.

**LinFix:** `KNOWN_PROVIDERS` + `CUSTOM_PROVIDER`; `parse_servers`; `is_dns_server`; `effective_servers`; `check_provider`; `apply_system_dns_x`; `dns.set_dns_config`, `set_dns_setting`, `set_dns_config`; `custom_servers`, `custom_last_check`, `provider`, `mode`, `scope`, `apply_all`, `dns_protocol`, `routing_custom_entry`, `save_custom`, `restore`, etc. No LinFix DNS-catalog auto-update; no custom list export/import found.

---

# 8. Backup, restore, update, rollback details

## NetFix `BackupService`

```text
BackupsRoot = AppData/NetFix/backups
MANIFEST_FILE = backup.json
SCHEMA_VERSION = 2
MAX_AUTO_BACKUPS = 5
```

Snapshot:

```text
Zapret1 C:\Zapret\...          → zapret.zip
Zapret2 C:\Zapret\v2\...       → zapret_v2.zip
hosts                          → hosts
DNS physical settings          → Dns state
NetFix settings.json           → settings.json
zapret_configs.json            → Zapret1 cache
zapret_configs_v2.json         → Zapret2 cache
current config V1 + V2
Zapret version + TgWsProxy version
running state Zapret + TgWsProxy
reason + timestamps + includes + baseline + auto + size + source
```

Fingerprints:

```text
SHA256 per file + relative path
stateFingerprint
zapretFingerprint
v2Fingerprint
ComputeArchiveFingerprint
ComputeFilesFingerprint
SameFileBytes
```

Create:

- `CreateAsync`, `Create`, `CreateLightIfChanged`, `EnsureBaselineAsync`;
- no duplicate unchanged backup; reuse; promote auto→manual;
- disk check;
- `PruneAutoBackups` only auto, not baseline/manual;
- `Gate`, `HoldsGate`, `AsyncLocal`.

Restore:

```text
Compare
→ no changes? return
→ safety backup
→ stage zip
→ verify readable
→ stop Zapret + WinDivert
→ restore only changed
→ DNS + hosts + settings + caches + current strategy + version
→ list mods
→ restart previously running
→ current config
→ rollback files + restart + recover
```

Source explicitly checks `diff`, `makeBackupFirst`, `safety`, `FailAndRecoverAsync`, `RollbackFilesFromSafetyAsync`, `DiscardStaging`, `ApplyStaged`, `StageArchiveAsync`, `.restore`, `.rollback`, `.old`, `stash`, `RestorePreserved`, `SavePreserved`, `ReplaceZapretFiles`, `KeptInPlaceFiles`, `PreservedRelativePaths`, `ReleaseManifestFile`, `RootBatNames`, `LooksLikeReleaseBat`, `ReadReleaseManifest`, `WriteReleaseManifest`, `mod_*.bat`, custom `.bat`.

## NetFix `ZapretVersionService`

- historical releases, not just latest;
- GitHub API + Atom fallback + retries + cache + `ReleaseCachePath`;
- stable versions; filter `rc`, `beta`, `alpha`, dashed; Zapret1 major `<=1`; Zapret2 major `==2`;
- `release zip`; generated URL `RELEASE_ZIP_URL_FORMAT`; `RELEASE_ZIP_URL_FORMAT`, `RELEASES_URL`, `RELEASES_FEED_URL`, `ReleaseCacheTtl`;
- `ReserveComponentProvider`; embedded `zapret-fallback.zip`, `zapret2-fallback.zip`, `tgwsproxy-fallback.exe`; SHA-256; `ReserveComponentMetadata`, `ReserveManifest`, `VerifyFileHashAsync`, `VerifyStreamHashAsync`;
- `InstallAsync`, `GetArchiveAsync`, `ReplaceZapretFiles`, `RestorePreserved`, `SavePreserved`, `.old`, `.restore`, `.rollback`;
- `PreserveRelativePaths`: `ipset-exclude-user`, `list-exclude-user`, `list-general-user`, `ipset-all`, `game_filter.enabled`, `youtube_ws.enabled`, `mod_*.bat`, custom `.bat`, etc.;
- `KeptInPlaceFiles`: `TgWsProxy`, `tgwsproxy_version.txt`;
- `ReplaceZapretFiles` deletes root files except kept + recursive subdirs except V1 protection; restore afterward;
- preserve currently applied list mods; `ZapretExtraDomains.EnsureTelegramLinksForZapret2`;
- restore current config only if it exists in selected version; otherwise ask choose new;
- `PinnedZapretVersion`, `pinVersion`, `.IsLatest`, rollback picker; don't remind / don't auto-update until explicit `Update`;
- `AutoDownloadService`, `CloudDiskDownloader`, `GitHubAvailabilityChecker`, `ComponentVersionService`, `UpdateService`, `UpdateWindow`, `VersionPicker`, `ReserveComponentProvider`, `ReleaseManifestFile`.

## LinFix update facts

- `_update_zapret_from_release`, `_update_zapret_sources`;
- `ARCHIVE_COPY`: `binaries`, `lua`, `blockcheck2.sh`, `blockcheck2.d`, `common`, `init.d`, `ip2net`, `mdig`, `nfq2`, `files`, `docs`, `Makefile`, `install_bin.sh`, `install_easy.sh`;
- explicitly **not** copy `config`, LinFix hostlists, DNS, custom settings;
- `PROFILE_FILES`, `BACKUP_DIR`, `zapret.save_profile`, `zapret.restore_profile`;
- current `_update_zapret_from_release` copies into existing dirs with `dirs_exist_ok=True`; **stale files not removed**; no `.old` full-directory swap; no pin; no historical picker; no embedded reserve in this helper; no full app backup;
- `GitHubWeb`, `release_assets`, `latest_tag`, `_open`, `_fetch_text`, retry; `asset_sha256` verification if provided; `ZAPRET_RELEASE_ASSET`, `ZAPRET_VERSION_FILE`, `remote.zapret_tag`, `remote.zapret_asset`, `remote.zapret_asset_url`, `remote.zapret_asset_sha256`; `updates.fetch_remote` uses latest; `check` not automatic update; `app` checks updates, does not auto-install.

---

# NetFix Mods: verified structure

Sources: `Services/Mods/ModScanner`, `ModActivator`, `ModPackager`, `StandardModsService`, `ListModBlock`, `DomainListValidator`, `MainWindow.Mods`, `MainWindow.xaml`, `Models.ModsModels`, `MainWindow.CreateMod`, `MainWindow.ImportMod`, `MainWindow.RecommendedMods`; Flowseal `.bat` strategy files.

## Not just per-site presets

**No, and more.** NetFix **Mods** are reusable Zapret packages, but there are **four types**, not only presets for specific sites:

```text
ModType.Strategy → .bat strategy (`strategy.bat`)
ModType.List     → domain / IP / CIDR list (`list.txt`), `TargetFile`, `SourceFileName`
ModType.Hosts    → raw hosts lines (`list.txt`)
ModType.Build    → scanned / packaged, no normal activation branch in `ExecuteToggleModActive`
```

A Strategy mod can contain a full Zapret `.bat`, which can create profiles for particular services, games, ports, domains, exclusions, `fake`, `multisplit`, `multidisorder`, `winws`, `winws2`, etc. But this is **not automatic proof that it is safe or tested**. NetFix checks compatibility:

```text
IsStrategyModCompatible
winws.exe  → Zapret1
winws2.exe → Zapret2
```

It rejects Zapret1 strategy mods on Zapret2 and vice versa; it does not automatically convert between them. `Flowseal` releases already have both Zapret1 and Zapret2 variants; don't assume all `.bat` in the wild work.

### Roots

```text
AppContext.BaseDirectory/Mods/strategies
AppContext.BaseDirectory/Mods/lists
AppContext.BaseDirectory/Mods/hosts
AppContext.BaseDirectory/Mods/builds
AppContext.BaseDirectory/Mods/_backup
```

### `mod.json`

```json
{
  "name": "...",
  "author": "...",
  "version": "...",
  "description": "...",
  "type": "strategy|list|hosts|build",
  "requiredBuild": "",
  "sourceFileName": "...",
  "targetFile": "...",
  "icon": "..."
}
```

The actual C# `ModMeta` uses JSON property naming policy `CamelCase` in `ModPackager`, case-insensitive reads in `ModScanner`. `ModScanner` reads `mod.json`, `strategy.bat`, `list.txt`, `FolderPath`, `IsActive`, `SortOrder`, `RequiredBuild`, `SourceFileName`, `TargetFile`, `Icon`. `type=strategy`, `list`, `build`, `hosts`. Unknown type falls back by folder type in scanner / Strategy in importer. `RequiredBuild` is metadata; don't claim automatic dependency installation unless checked.

### Strategy mods

- source `strategy.bat`;
- destination `mod_<folderName>.bat`;
- `InstallModBat`, `UninstallModBat`, `GetModBatName`;
- `InjectModConfig`, `RemoveModConfig`, `RemoveAllModConfigs`;
- `ZapretConfigCache.ValidConfigs`, `PartialConfigs`, `CurrentConfig`, `IsValid`, `IsFromMod`, `ModName`, `Name`, `SourceFileName`, `TargetFile`, `RequiredBuild`, `Icon`;
- on enable `InjectModConfig` removes same-name config then **inserts `mod_<dir>.bat` at front of `ValidConfigs`**, `IsValid=true`, `IsFromMod=true`, `ModName=...`; it does **not** itself run the mod or set `CurrentConfig`. User / NetFix strategy selection chooses it. Its wording “появится в списке Стратегия” is more precise than “strategy becomes active”.
- on disable `UninstallModBat`, `RemoveModConfig`; `CurrentConfig` cleared if it pointed to `mod_<dir>.bat`.
- backup restore `SavePreserved` preserves `mod_*.bat`, custom `.bat`, `PreservedRelativePaths`, etc.; `ZapretVersionService` `InstallAsync` `Rollback` etc.

### List mods

- `list.txt`, comments `#`, blank lines ignored in `ModActivator.ReadModDomains`; `DomainListValidator` can trim comments `#` and `//`, `#` inside line, report invalid lines separately; `ListModBlock` output itself strips empties;
- group by `TargetFile`, restricted `ResolveTargetFile`: only `.txt`, `Path.GetFileName`, containment in `lists/`, fallback `list-general.txt`, block `..`, absolute/path tricks;
- `TargetFile` defaults `list-general.txt`; placeholder `domain.example.abc`, or `203.0.113.113/32` for `ipset*`;
- generated block:
```text
# NetFix mods: begin
# NetFix mods: end
```
- `ListModBlock.Compose`, `RemoveBlocks`, `RemoveUnmarkedTail`, known lists, active lists, `present`, case-insensitive duplicate removal; inactive known mods are removed; user lines outside generated block preserved when `RemoveBlocks` succeeds; `RemoveUnmarkedTail` used only when no marked blocks;
- generated lists can route domains **through** Zapret or **exclude** from Zapret depending on target list (`list-general`, `list-google`, `list-exclude`, `ipset-all`, `ipset-exclude`, etc.); need check target + order + `nfqws2` profile before claiming effect;
- `ApplyListMods`, `ApplyListModsToAll`; `ApplyListModsToAll` applies to both Zapret1 + Zapret2 if installed; restart Zapret required for list changes; `_listsDirty`;
- `DomainListValidator` checks:
  - invalid whitespace, empty lines / comments skipped;
  - URL parts, `http://`, `https://`, ports, paths;
  - Cyrillic → punycode;
  - domain labels, leading/trailing hyphen, length, `*.example.com`, `*` patterns;
  - IPv4 + IPv6 + CIDR `/prefix`, max `/32` / `/128`, IPv4 leading zeros, malformed masks;
  - duplicates, `DomainListReport(ValidCount, Issues, NormalizedText)`, `DomainListIssue(Line, Text, Message, IsDuplicate)`, line number `Line`, original `Text`, `Message`, `IsDuplicate`, normalized `NormalizedText`, cleaned `ValidCount`, etc.;
  - `IPSet` `203.0.113.113/32` placeholder; `domain.example.abc` placeholder.

### Hosts mods

- `list.txt`; **every non-empty trimmed line is inserted raw**, including `#` comment lines; blank lines are skipped. Unlike `ModActivator.ReadModDomains`, `ApplyHostsModsLocked` does not skip comment-prefixed lines; inserted `#...` lines are harmless comments in `hosts`, but arbitrary `list.txt` content still needs review. **No `DomainListValidator` check is shown in `ApplyHostsModsLocked`.**
- `ApplyHostsMods`, `RemoveHostsModBlocks`, `HostsWriteLock`, backup `CreateLightIfChanged("Перед применением hosts-модов")`, `BackupService`;
- block:
```text
# --- NETFIX HOSTS MODS START ---
# [Mod Name]
...
# --- NETFIX HOSTS MODS END ---
```
- hosts lines can pin `IP hostname`, redirect, block, `0.0.0.0`, `127.0.0.1`, custom entries; **DPI list mods and hosts mods are not equivalent**;
- inactive mods removed; active hosts combined; blank trailing lines trimmed; `FlushDnsCache`; `GetSystemHostsPath`, `Sysnative` vs `System32`; `GetSystemHostsPath` backup;
- **warn if >10,000 non-empty lines**, potential DNS / internet degradation; user can cancel; app still applies if confirmed;
- hosts changes are effective immediately for DNS cache after `FlushDnsCache`, but browser may need restart; list mods need Zapret restart; strategy mods need selecting / applying;
- `_hostsDirty`;
- conflicts: `WarnAboutGeoHideConflict`, `dns_malw_link`, `geo_hide`, DNS name containing `malw`, `GeoHide`, `GeoHide + hosts-мод GeoHide`; **GeoHide DNS + hosts pin conflict**;
- `YtimgPinService` integration for `Превью YouTube`, `i.ytimg.com`, `CheckYoutubePreviewPin`; `YtimgPin` uses `i.ytimg.com`; verified actual `ListPath`, `ProbeAsync`, `KnownAddresses`, `DohEndpoints`, `Host`, `ProbePath`, `FlushDnsCache`.

### Recommended mods

`RecommendedMods`, `OfferRecommendedModsOnFirstVisit`, `ShowRecommendedModsDialog`, `FindRecommendedMods`, `RecommendedModsOffered`, `EnableRecommendedMods`, `RollBackRecommended`, `RecommendedModsLogHint`. **The recommended dialog contains eight verified suggestions** (plus separately shipped standard mods, reportedly thirty in NetFix v1.2.1 release notes; don't infer recommended-dialog count from that):

```text
Hosts:
- Превью YouTube                        → folder `Превью YouTube` / `YtimgPinService.ModFolderName`
- ChatGPT, Gemini, Claude, Spotify       → `dns_malw_link`, dns.malw.link, auto-updating
- Блокировка IP-логгеров                → `Блокировка IP-логгеров`

Lists:
- Instagram, Facebook, WhatsApp, Threads → `Meta - Instagram, Facebook, WhatsApp, Threads`
- X (Twitter)                            → `X (Twitter)`
- SoundCloud                             → `SoundCloud`
- Rutracker                              → `Rutracker`
- Nexus Mods, Modrinth, itch.io          → `Сайты модов - Nexus Mods, Modrinth, itch.io`
```

If DNS name containing `malw` is active, `dns_malw_link` hosts recommendation is skipped / unchecked to avoid conflict. `IsAutoMod` recognizes `dns_malw_link`, `geo_hide`. Recommended hosts are marked working immediately; recommended lists need Zapret restart. On partial failure, `RollBackRecommended`, but verify actual file content because `ModActivator` may have already written partial changes.

### `StandardModsService`

- `RestoreAsync`, `Restore standard mods`, `DownloadFirstWorkingAsync`, `CloudDiskDownloader`;
- Yandex Disk + Google Drive sources; `MaxPackBytes = 20 MiB`; `ArchiveFileName=NetFix_Mods_v1.zip`;
- `pack.json`, `mods` root, `strategies`, `lists`, `hosts`, `builds`; archive `<type>/<folder>/...`; `mod.json`; `.bat` scan;
- `FindValidMods`, `IsValidMod`, `AnalyzeBatFile`, `pack.json`, `ManifestName`, `ModManifestName`;
- rejects no `pack.json`, no `mod.json`, invalid JSON, dangerous `.bat`, unsafe `..`, absolute / empty segments, unknown type; skip unsupported entries.
- `AnalyzeBatFile` scans `.bat` recursively in `StandardModsService` for:
```text
powershell
curl
wget
certutil
reg add
schtasks
net user
http://
https://
ftp://
```
This scanner exists; **it is not called by `ModPackager.ImportAsync`, `CreateNewMod`, or `InstallModBat`.** It is called for bundled `StandardModsService` restoration. Don't claim arbitrary `.netfix-mod` imports are sandboxed.
- **Restores missing/broken standard mods, user can leave custom mods**: it doesn't touch other names; **name conflicts**: for each standard mod already at target it deletes that target directory recursively before moving the restored copy; no promise that user's same-named custom mod is preserved. It does not remove unrelated custom mods; which standard mods are in `NetFix_Mods_v1.zip` must be inspected separately.
- rollback/failure: `DeletePartialMod`, best effort; no full `BackupService.RestoreAsync` automatically in `StandardModsService.Install`; `ModActivator` has its own rollback in toggle operations. `BackupService` backups separate.

### `.netfix-mod` import/export

- `ModPackager.ExportAsync`, `.netfix-mod`, `mod.json`, `strategy.bat`, `list.txt`, `build`;
- `ModPackager.ImportAsync`, `CreateNewMod`, `ImportModWindow`, `CreateModWindow`, `SanitizeFileName`, `DeletePartialMod`, `RequiredBuild`, `TargetFile`, `Icon`, `SourceFileName`, `ModType`;
- **Strategy export** requires `strategy.bat`; **List / Hosts export** requires `list.txt`; `Build` export has no payload; other files / icons are not bundled.
- Safe file names invalid chars removed; not full secret scrub.
- `.netfix` whole-app backup is a **separate** `AppDataExportService`; `.netfix-mod` is per-mod; `BackupService` is snapshot backup.

### LinFix comparison

**Not found in LinFix.** No `ModScanner`, `ModActivator`, `ModPackager`, `StandardModsService`, `.netfix-mod`, `.netfix`, Zapret1 `winws`, Windows `.bat`, per-game `.bat`, hosts-mods block, `GameFilter`, `IPSet`, `DnsCatalog`-based recommended mods. `src/linfix/profiles.py` is NetworkManager profile matching, not Zapret strategy packs. LinFix `hostlist` / `merge_hostlist_file`, `add_to_hostlist`, `remove_from_hostlist`, `import_hostlist`, `load_hostlist_source`, `cfdomains`, `cfmemory`, `applystrategy`, `profiles`, `youtube`, `dns` provide individual features but not reusable per-site/game profile packs. LinFix `GeoHide` DNS exists; no `GeoHide` hosts conflict.

### Recommendation for LinFix

Prefer **safe LinFix-native profile packs**, not copying Windows `.bat`:

```text
mod.json
name/version/author/description/type
one or more named nfqws2 profiles
profile filters + payload + lua-desync + required Lua blobs
domain allowlists + excludes + ipset + hostlists + target sites
tests + tested_domains + verified result
license + source + checksum + signature
```

1. **Split portable per-site list mods first.** Reuse `merge_hostlist_file` `ListModBlock`, `DomainListValidator`, backup + atomic write. Support generated marker blocks + duplicate checks + safe `.txt`, no arbitrary shell.
2. **Strategy packs second.** Convert `winws2.exe` `.bat`, `%BIN%`, `%LISTS%`, `%LUA%`, Windows service, CRLF, `GameFilter`, `templates`, `imports`, `name`, `new`, `final`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`, `blobs`, `wssize`, `quic_upgrade`, `ALT*`, `Flowseal` to Linux `nfqws2`. Never `powershell`, `curl`, `wget`, `certutil`, `reg`, `sc`, `sc`, `hosts`, external downloads, arbitrary shell. Use `nfqws2 --dry-run`, `blockcheck2`, `verify_candidates`, real body + regression, sandbox test domains, backup + rollback.
3. **Do not port hosts-mods by default.** LinFix DNS + Zapret2 can address many cases without rewriting `/etc/hosts`. If explicitly needed, root + backup + diff + restore + `resolvectl` flush + `nmcli`, cap size, validate `IP hostname`, no secrets. No silent `FallbackDNS`, no silent custom→system, no arbitrary shell.
4. **Distribution.** `.netfix-mod`-like ZIP can work but require schema, allowed files, no symlinks, size limits, safe extraction, no `..`, safe names, no duplicates, checksum + optional signature, source/license, explicit enable; preserve user mods + active list; rollback on apply error. `DomainListValidator` is useful regardless.
5. **Recommended packs.** Offer opt-in verified LinFix packs rather than Windows-specific names. Separate `recommended`, `standard restore`, `custom create`, `import`, `export`. `StandardModsService` auto-updating hosts / DNS conflicts are NetFix-specific.

---

# 9. `AntiCheatBypassService`: precise verified behavior

Not to recommend as anti-cheat bypass.

Source verified:

```text
AntiCheatProcesses:
  easyanticheat
  easyanticheat_eos
  easyanticheat_eos_setup
  rustclient
  rust
  r5apex
  fortniteclient-win64-shipping
  deadbydaylight-win64-shipping
  squadgame
  unturned
  beservice
  battleye
  cod                 [new in v1.2.1 diff]
  modernwarfare       [new in v1.2.1 diff]
  blackopscoldwar     [new in v1.2.1 diff]
  blackops6           [new in v1.2.1 diff]
  vanguard            [new in v1.2.1 diff]
```

Also `EAC`, `BattlEye`, **`Ricochet` in XAML UI**, **Call of Duty / Ricochet in announcement**; no `Ricochet` process string in `AntiCheatBypassService`; no `Ricochet` in `ConflictDetector`. The Call-of-Duty-related names in source are **`cod`, `modernwarfare`, `blackopscoldwar`, `blackops6`, `vanguard`**, not explicit `Ricochet`. Source wording `Обходить античит` should not be read as proof of anti-cheat defeat; actual code **stops Zapret temporarily and restarts it**.

```text
StopZapretAndWinDivertAsync
→ ZapretServiceController.StopAsync(unloadDriver=true, keepAutostart=true)
→ Task.Delay(12000)
→ StartZapretAsync
```

Caution: `ZapretServiceController.KillWinws` kills **all** `winws`, `winws2`, not only NetFix-owned; `StopAsync` `sc stop`, `RemoveServiceAsync`, `sc delete`, `sc config start=demand`, `UnloadDrivers`, `UnloadDriversIfUnusedAsync`, `WinDivert`, `WinDivert14`, `CreateServiceAsync`, etc. Foreign Zapret conflict may have been reported by `ConflictDetector`, but stop/restart paths are not safe to port. **LinFix should not copy.**

---

# 10. Announcement claims checklist

| Claim / area | Verified in NetFix v1.2.1? | Precise note |
|---|---:|---|
| Redesign + light theme + onboarding + FAQ + menus | Yes | UI only, not a network algorithm; LinFix needn't copy. |
| Zapret2 + new strategies + Zapret1 switch | Yes | Zapret2 strategies primarily Flowseal `2.0.0`, core `zapret2`; Zapret1 preserved. |
| `FAKE TLS AUTO ALT4`, `ALT14` | Yes | Flowseal `2.0.0` files; not LinFix today. |
| YouTube WS | Yes | `GooglevideoWS`, `wssize`, custom Lua, modes; speed tradeoff; actual video test. |
| YouTube video download switch | Yes | `ZapretYoutubeWs`, `MainWindow.YoutubeWsHint`, `GameFilter`; applies if supported; check real video. |
| Correct status; false `ZapretGUI` matching | Partially | `IsWinwsRunning` checks only `winws`, `winws2`; `ConflictDetector` separately finds foreign Zapret; no explicit `ZapretGUI`. |
| Disabled Zapret remains disabled | Yes | `StopAsync(keepAutostart...)`; NetFix `SkipZapretOnBoot`; `sc config start=demand`; app has autostart toggle. Check actual Windows boot scenario; LinFix separate `set_zapret2_autostart`. |
| Start failure reason + antivirus help | Yes | `LastError`, `LastApplyError`, `OfferAntivirusHelp`, `ServiceDebugLog`, `DiagnosticsEngine`, `CreateServiceAsync`, `RemoveServiceAsync`, hints. Not prove exact antivirus cause; source says «похожа». |
| Strategy remains selected across update | Yes | `CurrentConfig`, `Cache`, `Preserved`, version installer tries reapply; if missing, choose anew. |
| Rollback + backup + any past version + pin | Yes | `BackupService`, `ZapretVersionService`, `PinnedZapretVersion`, `.old`, `pinVersion`, restore. |
| Right-click menu | Yes | `ConnExcludeButton` separate; `MainWindow.Home` `ContextMenu`; `TrayPopup`; actions restart/stop Zapret/TgWsProxy, stop/restart all, change strategy, configure launch, autostart triggers. |
| Restart all / stop only component / restart only component | Yes | `StopAsync`, `Start`, `StopZapret`, `StopTgWs`, `Restart`, scenario `ScenarioWindow`, `ScenarioSteps`, `UserLauncher`, `ConnExcludeButton`. |
| Configure launch | Yes | `ScenarioWindow`, `ScenarioSteps`, `Scenario`; `ScenarioSteps` = choose open site/program + disable/close component; `UserLauncher`. |
| Auto-enable on Discord / Telegram / selected app | Yes | `MainWindow.Triggers`, `UserLauncher`, `AutoEacBypass`, triggers; check conflicts. |
| Auto strategy | Yes, but off | `AutoRepair`; not auto choose strategy at initial setup unless `AutoSetup`; details above. |
| Recommended mods / restore defaults / custom icons | Yes | Mods; not relevant to LinFix core. |
| 30 mods / specific titles | Mostly verified | Release notes say **30** checked mods; `RecommendedMods` dialog has **8** suggestions; full `NetFix_Mods_v1.zip` titles were not enumerated. Verified recommended titles include `Превью YouTube`, `ChatGPT/Gemini/Claude/Spotify`, `Блокировка IP-логгеров`, `Instagram/Facebook/WhatsApp/Threads`, `X`, `SoundCloud`, `Rutracker`, `Nexus Mods/Modrinth/itch.io`. `StandardModsService` can restore standard pack; not a network algorithm. See full `Mods`. |
| Telegram file drag-drop | Yes | `MainWindow.Telegram`, Windows `DataFormats`, TgWsProxy launch user/admin fix; Windows-specific. |
| TgWsProxy respects enabled setting; stop really stops; disable TLS for CF | Yes | `AutostartTgWsProxy`, `EnableTgWsProxy`, `StopAsync`, `StopTgWs`, `TgWsProxySettingsService`, checkbox `TgWsNoSecureCB`, `ApplyTgWsNoSecureAsync`, `SetNoSecure`, `GetNoSecure`, restart if running; setting persisted by `TgWsProxySettingsService`. LinFix `start_tgws` doesn't consult enabled flag itself; app-level autostart does; no `disable TLS for CF proxy` found. |
| Combined logs + support report | Yes | `MainWindow.Logs`, `ServiceDebugLog`, `DiagnosticsEngine`, `AppDataExportService`; `SaveSupportReport`, `LogPath`; scrubbed username. |
| Connection analysis + exclude site | Yes | `ConnectionAnalysisService`, `ZapretTrafficMatcher`, `ConnExcludeButton`. |
| Seven sites checked simultaneously | **No** | `SiteProbe.All` has 7 sites; separate `DnsServiceCheckService` has 4; `SiteCheckWindow` checks list; `SiteProbe.ProbeAllAsync`. AutoRepair uses only `SiteProbe.Core` = 3. |
| Site response time | Partially | `SiteProbeResult.Milliseconds`, `ConnectionDetailModel`, Home `Задержка`; per-site check, but not full content correctness. |
| Custom DNS + IPv6 + `ai` + export/import + updates | Mostly | LinFix has custom IPv4/IPv6; NetFix `DnsCatalogService`, `DnsCustomListService`, `DnsManagerService`, `DnsProbeService`, `DnsServiceCheckService`; custom export in `DnsCustomListService`; auto `DnsCatalogService`. |
| Backups: DNS / hosts / Zapret / settings + restore only changed + pre-restore safety + rollback | Yes | `BackupService`. |
| `.netfix` transfer | Yes | `AppDataExportService`, `.netfix`, all settings/mods/statistics/tracks; separate from `BackupService`; LinFix no `.netfix`. |
| Anti-cheat `Call of Duty` + `Ricochet` | **Not verified** | See above. |
| `GoodbyeDPI`, `WARP`, `v2rayN`, `Happ`, `ZapretGUI`, `Ricochet` conflicts | Partially | `GoodbyeDPI`, WARP, `v2rayN`, `Happ`; other Zapret; no `ZapretGUI`, no `Ricochet`. |
| **Mods** | Yes | Four types: Strategy `.bat`, List, Hosts, Build. `mod.json`, `ModScanner`, `ModActivator`, `ModPackager`, `.netfix-mod`, `DomainListValidator`, `ListModBlock`, `StandardModsService`, recommended + restore + custom + import/export. Strategy `.bat` targets `winws` or `winws2`, injects `mod_*.bat`, doesn't itself set current; List uses generated marked blocks + safe `TargetFile`, restart; Hosts uses generated hosts block + backup + flush + warnings + conflicts; no sandbox for arbitrary custom `.bat`. **LinFix has no equivalent per-site/game profile packs / Zapret mods**; it has individual hostlists, DNS, profiles, LinFix extension points. See full `Mods` section. |
| `GameFilter`, `IPset`, `Youtube WS`, `TgWsNoSecure`, etc. | Mostly | `ZapretOptionsService`, `ZapretExtraDomains`, `ZapretPaths`, Flowseal `service.bat`, `TgWsProxySettingsService`; v1.2.1 user summary simplifies. |

---

# 11. What is missing in LinFix vs NetFix — actionable list

## Low-risk additions

1. **`nxdomain_spoofed` / `spoofed` DNS status**
   - raw DNS `RCODE`; `NXDOMAIN`; `authoritative`; `authority`; random txid; retries; known vs random domains;
   - don't treat no answer / NXDOMAIN / filtered domain / blocked DNS identically;
   - no raw packets saved; no secrets.

2. **Per-service DNS provider scoring**
   - `YouTube`, `Discord`, `Telegram`, `ChatGPT`, `Gemini`, optional custom;
   - `Ok`, `Limited`, `Fails`, reason;
   - IPv4 + IPv6; `RCode=3`, unusable address, `HTTP 403`, `429`, `451`, `403`, `5xx`, timeout; no auto apply.

3. **Read-only conflict scan**
   - `/proc`, exe path, process name; `systemctl`, `nft`, `ss`, `ip`;
   - `GoodbyeDPI`, `ByeDPI`, `SpoofDPI`, `WARP`, `v2rayN`, `xray`, `Happ`, `Mihomo`, `Hiddify`, `Amnezia`, `Outline`, `Clash`, `Vanguard`, etc.;
   - other `nfqws`, other `nfqws2`, other Zapret, other TgWsProxy, VPN interfaces;
   - don't kill; print conflict + hint; don't restart Zapret automatically.

4. **Hang watchdog for `blockcheck2`**
   - `silence_limit`, `first_item_limit`, `first_config_limit`, `output_drain_limit`;
   - kill only owned process tree; `killpg`; cleanup stray test `nfqws2`; restore service; `nft`; `lock`; `partial_results`; `hung` reason; `event` + logs + UI status.

5. **TCP prerequisite diagnostic**
   - check `sysctl net.ipv4.tcp_timestamps`; explain strategies using `tcp_ts`, `tcp_ts_up`; offer explicit `sysctl -w` only after confirmation; no silent change.
   - check required Lua scripts + blobs + syntax + `nfqws2 --dry-run`; `mdig`; `nft`; `nfqueue`; `nft` fwmark/qnum; currently many checks exist, this is incremental.

6. **Support bundle**
   - `doctor`, `netdiag`, `blockcheck.output`, logs, `nft`, `nfqws2` args sanitized, `nft`, `systemctl`, version, current profile, `nfqws2` config sanitized, `hostlist` stats not raw secrets, conflicts; scrub secrets, raw DNS, proxy secret, passwords, hostnames if needed; no arbitrary shell.

## Strategy tests

Create sandbox test harness for **whole converted Flowseal profiles**, not just `lua-desync`:

```text
current LinFix
ALT14
FAKE TLS AUTO ALT4
GooglevideoWS ws-disorder
GooglevideoWS ws-disorder2
GooglevideoWS ws-fake
GooglevideoWS + current YouTube profiles
QUIC drop fallback
circular profile
```

**Do not add defaults before measurement.**

### Test matrix

```text
YouTube home + real video + speed + preview
Discord
Telegram
googlevideo
YouTube API + GGC + ytimg + gstatic
QUIC + UDP
TLS 1.2 + TLS 1.3
HTTP + HTTPS
CF/Telegram LinFix targets
body 256 KiB + H2 + full page
random NXDOMAIN + known NXDOMAIN + NXDOMAIN + spoof checks
already-working sites regression
first matching profile order
restart + rollback + restore
rate-limit + hang + conflict + no-network cases
```

### Required test profile checks

- `multidisorder`, `multisplit`, `fake`, `hostfakesplit`, `udplen`, `send`, `syndata`, `fakedsplit`, `quic_upgrade`, `wssize`, `circular`, `syndata`, `ip_id`, `tcp_*`, `seqovl`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`, `Lua blobs`;
- `nfqws2 --dry-run`; `lua_compat_ver=6` check; `nfqws2` version compatibility; `blockcheck2` parsing;
- `applystrategy` backup + restore + restart; `verify_candidates`; `blockcheck_stop`.

## Safe auto repair

Only after strategy sandbox + backup/restore are reliable:

```text
auto_repair = false
checks = broken + baseline
candidates = verified strategies only
FailuresBeforeRepair = 2
RepairNormalInterval = 3m
RepairRecheckInterval = 40s
RepairWindow = 1h
MaxRepairsPerWindow = 3
recheck_after = 6s
save original + current
restore original if no improvement
restart + verify + rollback on error
rate-limit + cooldown
notify + log + explain
explicit user opt-in
```

## Backup + update

Add LinFix-native `backup`:

```text
backup create/list/compare/restore
manifest + sha256 + timestamp + reason + version
/opt/zapret2 full relevant tree
LinFix config + hostlists + DNS + current strategy + service state
hosts only if ever modified
restore-only-changed
safety backup + rollback + restart verify
```

Add version operations:

```text
list historical Zapret2 releases
install version
rollback
pin / don't remind
asset + asset_url + sha256
safe replace + stale file cleanup
restore preserved lists/custom profiles + mods
safe `.old` + staging
```

## `GooglevideoWS` implementation sketch

```text
flag file or config profile = disabled/ws-disorder/ws-disorder2/ws-fake
vendor Flowseal Lua with license + NOTICE
vendor required blobs
add profile only for googlevideo.com
prepend or append according to profile order, test first matching
nfqws2 syntax check + backup + rollback
explicit confirmation; nothing applied by default
reuse `videocheck`, `check_youtube_video`, `test_youtube_profiles`, `apply_best`, `restore original`
add `GooglevideoWS` profile + include it in `profiles` list
real video + speed test; no regression for `ALT9`, `ALT11`, `QUIC drop`, current LinFix
```

## `ALT14` / `FAKE TLS AUTO ALT4` porting checklist

- convert `.bat` `start`, `^`, `%BIN%`, `%LISTS%`, `%LUA%`, `GameFilter`, templates, `imports`, Windows paths;
- convert `winws2`→`nfqws2`, `WinDivert`→nft/NFQUEUE;
- map Flowseal `lua-init`, `lua-desync`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`, `filter`, `name`, `new`, `final`;
- verify all `lua-desync` verbs and args against installed `nfqws2` + Flowseal Lua;
- verify `stun2`, `tls_sochi_park`, `quic_google*`, `ACTIVE_*`, `fake_default_tls`, `tls_google*`, `tls_sferum`, `zero4`, `gz`, `tls_sferum`, `tls_mod`, `sni`, `dupsid`, `rnd`, etc.;
- preserve license / NOTICE;
- preserve first matching profile order;
- run full regression.

---

# 12. Final recommendation

**Practical order:**

1. **DNS spoof + per-service checks + conflict scan + hang watchdog + support bundle** (low risk, immediate diagnostic value).
2. **Test `ALT14`, `FAKE TLS AUTO ALT4`, `GooglevideoWS`, `quic_upgrade`, `circular`, converted full profiles** in sandbox; measure; don't change LinFix defaults.
3. **Connection analysis + per-site exclusion** with backup + restart + verify.
4. **Opt-in auto repair** only after verified strategy cache + baseline checks + full restore/rollback + rate limits.
5. **Unified backup/restore + version rollback + pin + safe update preservation** after basic backup invariants are proven.

**Single best first concrete step:** implement read-only diagnostics first, then a test-only **`ALT14`** profile comparison. Keep `nothing applied by default`, `explicit_confirm`, `backup + rollback`, `no silent`, `nfqws2 system DNS not changed`, `apply_all=false`, `scope=zapret_only`, `no secrets`, `no raw DNS`, `no arbitrary shell`, honest `nfqws2_changed` / `system_dns_changed` / `nftables_changed` / `mdig_changed`.

Do **not** copy NetFix's global `StopAsync`, silent backups, header-only `SiteProbe`, anti-cheat restart, or no-rollback auto repair. LinFix can implement the same ideas **more safely**.

---

# 13. Source map

## NetFix

```text
Services/ZapretVersionService.cs
Services/ZapretPaths.cs
Services/ZapretConfigService.cs
Services/ZapretServiceController.cs
Services/ZapretSwitchService.cs
Services/ZapretOptionsService.cs
Services/ZapretExtraDomains.cs
Services/ZapretYoutubeWs.cs
Services/Mods/YtimgPinService.cs
Services/ZapretTrafficMatcher.cs
Services/ConnectionAnalysisService.cs
Services/DnsEtwMonitor.cs
Services/DnsProbeService.cs
Services/DnsServiceCheckService.cs
Services/DnsCatalogService.cs
Services/DnsCustomListService.cs
Services/DnsManagerService.cs
Models/DnsCatalogModels.cs
Models/DiagModels.cs
Services/SiteProbe.cs
Services/DiagnosticsEngine.cs
Services/ConflictDetector.cs
Services/ConfigTestWatchdog.cs
Services/BackupService.cs
Services/AppDataExportService.cs
Services/AutoDownloadService.cs
Services/AutoSetupService.cs
Services/ReserveComponentProvider.cs
Services/CloudDiskDownloader.cs
Services/GitHubAvailabilityChecker.cs
Services/UpdateService.cs
Services/AntiCheatBypassService.cs
Services/UserLauncher.cs
Services/UserIdleMonitor.cs
Services/TgWsProxySettingsService.cs
Services/TgWsProxy*.cs
MainWindow/Zapret/MainWindow.ZapretGeneration.cs
MainWindow/Zapret/MainWindow.Components.cs
MainWindow/Zapret/MainWindow.PostStart.cs
MainWindow/Zapret/MainWindow.StartCancel.cs
MainWindow/Zapret/MainWindow.Services.cs
MainWindow/Zapret/MainWindow.Triggers.cs
MainWindow/Zapret/MainWindow.Conflicts.cs
MainWindow/Zapret/MainWindow.VersionPicker.cs
MainWindow/Zapret/MainWindow.YoutubeWsHint.cs
MainWindow/Zapret/MainWindow.YtimgPin.cs
MainWindow/Zapret/MainWindow.ZapretExtras.cs
MainWindow/Zapret/MainWindow.ZapretGeneration.cs
MainWindow/Network/MainWindow.Connections.cs
MainWindow/Network/MainWindow.SiteCheck.cs
MainWindow/Network/MainWindow.Diagnostics.cs
MainWindow/Network/MainWindow.*.cs
MainWindow/Backups/*
MainWindow.xaml
Views/ZapretConfigWindow*.cs
Views/SiteCheckWindow*.cs
Views/Scenario*.cs
TrayPopup*.cs
```

## Flowseal `2.0.0`

```text
general (ALT14).bat
general (FAKE TLS AUTO ALT4).bat
general (ALT11).bat
general (ALT12).bat
general (ALT13).bat
general (ALT).bat
general (ALT2-ALT10).bat
general (EXP).bat
general (FAKE TLS AUTO*).bat
general (SIMPLE FAKE*).bat
general.bat
service.bat
lua/blobs.lua
lua/quic-upgrade.lua
lua/wssize-compensate.lua
lua/wssize-retry.lua
lua/zapret-lib.lua
lua/zapret-antidpi.lua
bin/stun2.bin
bin/tls_clienthello_sochi_park.bin
bin/quic_initial_www_google_com*.bin
bin/tls_clienthello_www_google_com*.bin
...
```

## LinFix

```text
src/linfix/blockcheck.py
src/linfix/applystrategy.py
src/linfix/api.py
src/linfix/dns.py
src/linfix/sitecheck.py
src/linfix/youtube.py
src/linfix/videocheck.py
src/linfix/guard.py
src/linfix/updates.py
src/linfix/github_web.py
src/linfix/helper.py
src/linfix/zapret.py
src/linfix/profiles.py
src/linfix/cfmemory.py
src/linfix/cfprofile.py
src/linfix/proxyprobe.py
src/linfix/netdiag.py
src/linfix/netdiag_history.py
src/linfix/netstate.py
src/linfix/gtk/screens/doctor.py
src/linfix/gtk/screens/dns.py
src/linfix/gtk/screens/sitecheck.py
src/linfix/gtk/screens/settings.py
src/linfix/gtk/screens/logs.py
packaging/debian/*
packaging/*
docs/*
tests/test_blockcheck.py
tests/test_blockcheck_domains.py
tests/test_applystrategy.py
tests/test_zapret_profiles_order.py
tests/test_dns.py
tests/test_sitecheck.py
tests/test_video*.py
tests/test_youtube.py
tests/test_guard*.py
tests/test_update*.py
```

---

# 14. Reproduction

NetFix:

```bash
git clone https://github.com/rupleide/NetFix.git
cd NetFix
git checkout v1.2.1
git diff v1.2.0 v1.2.1
```

Flowseal:

```bash
git clone --branch 2.0.0 https://github.com/Flowseal/zapret-discord-youtube.git
cd zapret-discord-youtube
ls general*.bat
less 'general (ALT14).bat'
less 'general (FAKE TLS AUTO ALT4).bat'
less service.bat
less lua/quic-upgrade.lua
less lua/wssize-compensate.lua
less lua/wssize-retry.lua
```

LinFix current checks:

```bash
cd /home/alex/LinFix
PYTHONPATH=src python3 -m pytest tests/test_blockcheck.py tests/test_applystrategy.py tests/test_zapret_profiles_order.py tests/test_dns.py tests/test_sitecheck.py
```

Test `nfqws2` syntax before applying anything. Backup `/opt/zapret2/config`, current profiles, hostlists, DNS, `/etc/hosts` if touched. Apply only to test domains. Restore + restart + verify rollback. Do not run privileged apply steps without explicit user confirmation.

---

# 15. Structured improvement plan

## Блок 1. Единая «Диагностика доступности»

**Текущая основа LinFix:** `netdiag`, `netdiag_history`, `sitecheck`, `doctor`, `proxyprobe`, `videocheck`, `mtufix`, `check_provider`, логи и история проверок.

1. **Сделать единый диагностический экран.**
   Объединить `netdiag`, `sitecheck`, `doctor`, `check_provider` и логи в один отчёт: что проверено, что не проверено, что блокируется, какие проверки пропущены и какие действия можно предложить.

2. **Сохранить и расширить проверки Telegram.**
   Оставить проверку пяти Telegram-датацентров по портам `443`, `80`, `5222`, базовых узлов интернета, DNS, медиа, TgWsProxy и текущего статуса Zapret. Показывать задержки, причины ошибок, отдельные результаты по DC/портам и итоговый вердикт.

3. **Добавить диагностику Discord.**
   Проверять доступность gateway, API, media, TCP и ограниченный набор UDP-портов. Явно отличать «UDP отвечает» от полноценной проверки голосового звонка, если реальная проверка голосового протокола не реализована.

4. **Расширить проверку DPI / SNI.**
   Проверять доступность того же IP с настоящим SNI и с нейтральным SNI, отличать `RST`, `timeout`, ошибку и успешное соединение, определять `SniBlock`, использовать `sitecheck` для произвольного домена. Не выдавать проверку handshake за проверку корректности сертификата.

5. **Проверять реальный контент, а не только доступность.**
   Добавлять параллельные проверки популярных сервисов, время ответа, HTTP status, загрузку страницы, body / media, `H2`, `256 KiB`, YouTube video / speed, Discord, Telegram, `ChatGPT`, `Gemini`, `YouTube`, `Discord`, `Telegram`, `Rutracker`, `CF`. Результаты `Ok`, `Limited`, `Fails` сопровождать понятной причиной.

6. **Выводить собранные, но сейчас не показанные поля.**
   Показывать `DnsResult`, `DpiResult`, `BlockType`, `Recommendations`, `Discord`, `Media`, `Udp`, подробности по DNS/SNI, вердикты и рекомендации. Не ограничиваться только кратким summary.

7. **Сохранять историю диагностики.**
   Хранить время, сеть, провайдера, текущую стратегию, результаты по проверкам и рекомендациям, чтобы можно было сравнивать состояние до и после изменений.

---

## Блок 2. DNS: защита, provider scoring, custom DNS, catalog

**Текущая основа LinFix:** `system`, `custom`, `plain`, `dot`, `doh`, `KNOWN_PROVIDERS`, `CUSTOM_PROVIDER`, `mdig`, `nfqws2 + mdig`, `check_provider`, `mdig_custom_resolve`, `apply_system_dns_x`, `apply_system_dns_x_rollback`, `sitecheck`.

1. **Добавить отдельную проверку DNS-подмены.**
   Добавить статус `nxdomain_spoofed` / `spoofed`, проверку `NXDOMAIN`, `RCODE`, `authoritative`, `authority`, random transaction id, повторы, `NoAnswer`, `Ok`, `Error`; отличать нет ответа, заблокированный DNS, NXDOMAIN и намеренную фильтрацию.

2. **Проверять DNS через разные источники.**
   Сравнивать system DNS с защищённым reference DNS, DoH и `1.1.1.1`, known-existing + known-NXDOMAIN + random `.invalid`, A + AAAA, отдельные результаты по доменам и провайдерам.

3. **Оценивать DNS provider по сервисам.**
   Добавить per-service `DnsServiceCheck`: `YouTube`, `Discord`, `Telegram`, `ChatGPT`, `Gemini`, optional custom. Проверять resolve, NXDOMAIN, unusable address, `RCode`, timeout, `HTTP 403`, `429`, `451`, `5xx`, успех; результаты `Ok / Limited / Fails`; различать DNS-ошибку, блокировку самого сервиса и запрет со стороны сервиса.

4. **Улучшить custom DNS.**
   Оставить текущие IPv4 + IPv6 custom servers, `plain`, `dot`, `doh`, real `A` / `AAAA`, `mdig`, `check_provider`, `custom_last_check`; добавить export / import списков custom DNS, лимиты, duplicate checks, safe validation, schema version, rollback.

5. **Рассмотреть signed revisioned DNS catalog.**
   Добавить обновляемый каталог DNS-провайдеров: `name`, `description`, `primary`, `secondary`, `primary6`, `secondary6`, `doh`, `revision`, `schemaVersion`, `tags` (`ai`, `family`, `adblock`, `fast`, `private`, `doh`, `unstable`); checksum / optional signature, safe source fallback, cache, no downgrade, no auto-apply, explicit user selection.

6. **Усилить применение системного DNS.**
   Оставить текущие backup + rollback + verify + no-silent invariants. Добавить `FallbackDNS` handling, `ignore-auto-dns`, `DNS=X`, `~.`, `DNSStubListener`, `nmcli`, `resolvectl`, `systemd-resolved`, NetworkManager / ifupdown paths, проверку `system_dns_changed`, `nfqws2 system DNS not changed`, `apply_all=false`, `scope=zapret_only`.

7. **Per-site DNS + Zapret apply.**
   Добавить per-site DNS checks, `nfqws2 + mdig`, `dry-run`, `apply`, `ipset`, `hostlist`, per-site exclusion, `no silent`, `no raw DNS`, `no secrets`, backup + restart + verify + rollback.

---

## Блок 3. Conflict scan + проверка среды

**Текущая основа LinFix:** `doctor`, `detect_zapret`, `find_nfqws_processes`, `vpn_interfaces`, `nft`, `nfqueue`, `blockcheck`, `nfqws2`, `mdig`, `nft` checks, `stray_processes`.

1. **Добавить read-only scan конфликтов.**
   Найти `GoodbyeDPI`, `ByeDPI`, `SpoofDPI`, `WARP`, `v2rayN`, `xray`, `Happ`, `Mihomo`, `Hiddify`, `Amnezia`, `Outline`, `Clash`, `Vanguard`, `ZapretGUI`, `Ricochet`, `ExitLag`, `NoPing`, `WTFast`, `Neko*`, `Throne`, другие `nfqws`, `nfqws2`, Zapret, `TgWsProxy`, VPN. Показывать process name, PID, exe path, service name, hint; **не убивать чужие процессы**.

2. **Проверять совместимость Zapret2.**
   Проверить версию `nfqws2`, `lua_compat_ver`, `blockcheck2`, required Lua scripts, required blobs, `nfqws2 --dry-run`, syntax, `mdig`, `nft`, `nfqueue`, `fwmark`, `qnum`, `nftables`, systemd, `zapret2`, `ipset`, `hostlist`, `in-range`, `out-range`, `payload`, `name`, `new`, `final`, `templates`, `imports`.

3. **Проверять `TCP timestamps`.**
   Показывать `sysctl net.ipv4.tcp_timestamps`, объяснять зависимость стратегий с `tcp_ts`, `tcp_ts_up`, `tcp_seq`, `tcp_ack`, `ip_id`; предлагать `sysctl -w` только после явного подтверждения.

4. **Проверять порядок профилей.**
   Показывать first matching profile, which profile handles domain/IP/port, included / excluded domains / IP, `ipset`, `hostlist`, `GameFilter`, `IPSet`, `payload`, `filter`, `in-range`, `out-range`, `name`, `new`, `final`, current generated `NFQWS2_OPT`, backup location.

5. **Проверять TgWsProxy.**
   Отдельно показывать enabled setting, actual running state, listening address / port, `proxy` link, secret hidden, `CF-домены`, `H2`, `WS`, `CF memory`, `remember` / `recall`, `order`, `failed`, `check`, `rotation`, source, restart status; режим `disable TLS for CF proxy`, если поддерживается runtime.

---

## Блок 4. Защита от зависаний и надёжное тестирование

**Текущая основа LinFix:** `blockcheck`, `_LineReader`, `_stop_group`, `blockcheck_stop`, `stray_processes`, `lock`, `scan_in_progress`, `timeout`, `cancel`, `applystrategy`, `verify_candidates`, backup + restore.

1. **Добавить watchdog для `blockcheck2`.**
   Контролировать `silence_limit`, `first_item_limit` / `first_config_limit`, `output_drain_limit`, total timeout, per-domain timeout, per-profile timeout. При зависании останавливать только собственные процессы, kill process tree, `killpg`, очищать test `nfqws2`, `nft`, lock, temp files, stray test process; восстанавливать сервис и исходный config.

2. **Не терять частичные результаты.**
   Сохранять `output`, `partial_results`, `streamed`, `works_without_bypass`, found candidates, `hung` reason, `event`, `logs`, `check_domain`, progress, `status`, `error`; отмечать, что результат неполный, а не считать его успешным.

3. **Расширить проверку кандидатов.**
   Проверять не только `lua-desync`, а **всё состояние профиля**: filters, ports, payload, in/out range, hostlist, ipset, excludes, `name`, `new`, `final`, `lua-init`, `lua-desync`, `multi-profile`, first matching order, `nfqws2` syntax, real body, media, regression, `blockcheck2`, restart + rollback + restore.

4. **Добавить hang / failure logs.**
   Сохранять `ServiceDebugLog`, `config_test.log`, `event`, `blockcheck.output`, `partial`, `hung`, `restore`, `rollback`, `error`, `result`, `support`; UI показывает кнопки `Cancel`, `Stop`, `Retry`, `Report`.

---

## Блок 5. Support bundle

1. **Создать одну кнопку `Сохранить отчёт`.**
   Собрать `doctor`, `netdiag`, `sitecheck`, `blockcheck.output`, logs LinFix / Zapret2 / TgWsProxy, `systemctl`, `journal`, `nft`, `nftables`, `ss`, `ip`, `nfqws2`, `mdig`, version, `lua_compat_ver`, current profile, sanitized args, sanitized config, hostlist stats, DNS snapshot, conflicts, app status, `BlockType`, `Recommendations`, `error`, `event`, `netdiag_history`.

2. **Сделать sanitization.**
   Скрыть secrets, proxy secret, passwords, keys, raw DNS, hostnames if needed, user home, username, personal data, `FallbackDNS`, custom DNS secrets; **no arbitrary shell**, **no secrets**, **no raw DNS**; no secrets in logs / event / backup notes; safe output file; ready-to-send report.

3. **Разделить `Copy`, `Save`, `Clear logs`.**
   Добавить copy / save report, combined logs, clear logs, export diagnostic JSON, safe Markdown / ZIP report; указывать, что очищается и что сохраняется.

---

## Блок 6. Sandbox-тестирование новых Zapret-стратегий

**Цель:** перед добавлением по умолчанию проверять новые профили отдельно, на test domains, с backup + rollback.

1. **Создать test harness.**
   Сравнивать current LinFix, current `ALT9`, `ALT11`, `QUIC drop`, `ALT14`, `FAKE TLS AUTO ALT4`, `GooglevideoWS`, `quic_upgrade`, `circular`, `Flowseal`, converted Flowseal profiles, `ws-disorder`, `ws-disorder2`, `ws-fake`, `wssize`, `fake`, `multidisorder`, `multisplit`, `udplen`, `send`, `syndata`, `fakedsplit`, `hostfakesplit`, `ip_id`, `tcp_*`, `seqovl`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`, `Lua blobs`. Только test-only, **nothing applied by default**, explicit confirmation, backup + rollback, first matching profile preserved, regression checks.

### Отдельные стратегии

2. **`ALT14`.**
   Портировать **многопрофильную** стратегию, а не один `multidisorder`. Проверить `Domain Quic`, `Discord`, `Discord Media`, `YouTube`, `Domain TLS`, `IP Quic`, `IP TLS`, `GameFilter`, `fake`, `multidisorder`, `multisplit`, `udplen`, `send`, `syndata`, `stun2`, `tls_sochi_park`, `quic_google*`, `fake_default_tls`, `ACTIVE_*`, `ip_id`, `tcp_ts`, `tcp_ack`, `tcp_seq`, `midsld`, `sld`, `endhost`, `midsld-1`, `midsld+2`, `sld+2`, `sld+3`. Сначала измерить; не считать upstream `+30%` результатом LinFix.

3. **`FAKE TLS AUTO ALT4`.**
   Протестировать `fake`, `multisplit`, `multidisorder`, `send`, `syndata`, `quic_upgrade`, `hostfakesplit`, `fakedsplit`, `udplen`, `payload=all`, `tls_mod`, `sni`, `dupsid`, `rnd`, `tls_clienthello_*`, `quic_initial_*`, `fake_default_tls`, `zero4`, `gz`, `tls_google*`, `tls_sferum`; проверить TLS1.2 / TLS1.3, QUIC, real body, regression.

4. **`GooglevideoWS`.**
   Добавить **optional** separate `googlevideo.com`, disabled / `ws-disorder` / `ws-disorder2` / `ws-fake`. Проверить `wssize`, `wssize_compensate`, `wssize_first_retry`, `wssize:wsize=1:scale=1`, `multidisorder`, `fake`, `gz`, `scale`, `wsize`, `forced_cutoff`, `ipcache-hostname`, `wf-tcp-empty`, `payload`, `in-range`, `out-range`; vendor Flowseal Lua + required blobs + license + NOTICE. **Проверка реального видео уже есть:** `videocheck.probe_video`, `probe_report`, `check_youtube_video`, `api.test_youtube_profiles`, `helper.action_youtube_test`, GUI `check_youtube_video`, `test_youtube_profiles`; `ALT9` / `ALT11`, real stream `128 KiB`, `first_byte_ms`, `speed_kbps`, fallback, `apply_best`, restore original / apply best. Основное дополнение — **добавить `GooglevideoWS` как candidate/profile**, переиспользовать checking machinery, добавить его в `profiles` list; не создавать видео-проверку заново. Проверять real video + speed + no regression, не только доступность страницы. Сохранить `QUIC drop` как отдельный explicit emergency mode; сначала тестировать `ws-disorder`. Предупредить о возможном падении скорости.

5. **`quic_upgrade`.**
   Отдельно проверить QUIC v1 Initial → extra synthetic QUIC v2 attempt, `quic_v1`, `quic_v2`, `DCID`, `SCID`, `header`, `padding`, `rawsend`, coexistence original v1 + extra v2, `replay_first`, `payload`, `UDP`, QUIC service behavior; `nfqws2` version + Lua compatibility; side effects.

6. **`circular`.**
   Test-only per-host adaptive switching. Проверить `strategy=1..N`, no gaps, `final`, per-host state, `automate_host_record`, `automate_conn_record`, `standard_failure_detector`, `standard_success_detector`, incoming `RST`, HTTP `302` / `307`, retransmissions, UDP in/out, `inseq`, `maxseq`, `retrans`, `maxtime`, `fails`, `reset`, `hostkey`, `nld`, `key`, rate / scope; сравнить packet-level auto-switching с external `SiteProbe`, body checks, `sitecheck`, `check_site`, real video. Не включать silently.

### Тестовая матрица

7. **Обязательные сценарии.**
   `YouTube`, real video + speed + preview, `googlevideo`, `YouTube API + GGC + ytimg + gstatic`, `Discord`, `Telegram`, `CF`, `Rutracker`, `HTTP`, `HTTPS`, `TLS`, `QUIC`, `UDP`, `H2`, full page, `body 256 KiB`, `already-working sites`, no regression, no hangs, no collateral damage, restart + rollback + restore, no-network, conflict, rate-limit, profile order.

8. **Портирование `.bat`.**
   Конвертировать `winws2.exe`, `.bat`, `%BIN%`, `%LISTS%`, `%LUA%`, `BIN`, `LISTS`, `LUA`, `CRLF`, Windows service, Windows paths, `GameFilter`, `IPSet`, `templates`, `imports`, `name`, `new`, `final`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`, `filter`, `lua-init`, `lua-desync`, `winws2` → `nfqws2`, WinDivert → nft/NFQUEUE. **Не копировать verbatim**; verify `lua-desync`, `lua-init`, `payload`, `filter`, `hostlist`, `ipset`, `excludes`, `name`, `new`, `final`, `templates`, `imports`, `send`, `syndata`, `fakedsplit`, `multidisorder`, `multisplit`, `hostfakesplit`, `udplen`, `wssize`, `quic_upgrade`, `circular`, `stun2`, `tls_sochi_park`, `quic_google*`, `ACTIVE_*`, `zero4`, `gz`, `fake_default_tls`, `tls_google*`, `tls_sferum`, `tls_mod`, `sni`, `dupsid`, `rnd`. Не использовать `powershell`, `curl`, `wget`, `certutil`, `reg`, `sc`, `hosts`, external downloads, arbitrary shell.

---

## Блок 7. Connection analysis + per-site exclusion

**Текущая основа LinFix:** `check_site`, `add_to_hostlist`, `remove_from_hostlist`, `merge`, `merge_hostlist_file`, `nfqws2 + mdig`, `dry-run`, `apply`, `ipset`, `hostlist`, `read_profiles`, `active_profile_for`, `sitecheck`, `nft`, `mdig`, `check_provider`, `nfqws2`, `nft`.

1. **Показывать per-app connection routing.**
   Для каждого приложения / соединения показывать PID, process name, exe path, remote + local IP, ports, protocol, state, traffic totals, speed, domain, DNS source, `hosts`, VPN / direct, Zapret / TgWsProxy / VPN / direct, `Zapret`, `TgWsProxy`, `VPN`, `nfqws2`, `nft`, `fwmark`, `qnum`, current config, match reason, profile, filters, `hostlist`, `ipset`, `exclude`, `payload`, `in-range`, `out-range`, `name`, `new`, `final`, `GameFilter`, `IPSet`, `wf-*`, `wf-tcp-out`, `wf-udp-out`, verified NetFix `wf-tcp` / `wf-udp` discrepancy; `Domain`, `IP`, `Port`, `Protocol`, `Remote`, `Local`, `State`, `Route`, `Adapter`, `Gateway`, `DNS`, `Hosts`.

2. **Добавить per-site exclusion.**
   Кнопка `Исключить domain / IP из Zapret`, выбор domain vs IP, `www.` strip, `list-general`, `list-google`, `list-exclude`, `list-exclude-user`, `ipset-all`, `ipset-exclude`, `ipset-exclude-user`, LinFix `zapret-hosts-user-exclude`, `zapret-hosts-user`, `zapret-hosts`, `zapret-ip`, `zapret-ip6`, `merge`, `add`, `remove`, backup + atomic + restart + verify; если Zapret выключен — применить при следующем запуске.

3. **Добавить per-site actions.**
   `check_site`, `sitecheck`, `add_to_hostlist`, `remove_from_hostlist`, `nfqws2 + mdig`, `dry-run`, `apply`, `ipset`, `hostlist`, `DNS`, `SNI`, `PMTU`, `MTU`, `desync`, `strategy`, `conflict`, `exclude`, `restart`, `verify`, `rollback`; no harm to other sites; first matching profile checks; baseline checks.

---

## Блок 8. Opt-in auto repair

**Текущая основа LinFix:** `pick_strategy`, `verify_candidates`, `applystrategy`, `blockcheck`, `apply_strategy`, `backup`, `restore`, `restart`, `guard`, `watchdog`, `cfmemory`, `sitecheck`, `netdiag`, `videocheck`, `nothing applied`, `explicit_confirm`, `rollback`.

1. **Добавить `auto_repair`, выключенный по умолчанию.**
   Только explicit user opt-in; no silent changes; no applying by default; per-attempt confirmation для one-shot; automatic mode only if user explicitly enables it; no auto system DNS / no silent FallbackDNS / no arbitrary shell / no secrets; honest `nfqws2_changed`, `nftables_changed`, `mdig_changed`, `system_dns_changed`, `apply_all=false`, `scope=zapret_only`.

2. **Использовать checks.**
   `checks = broken + baseline`, `FailuresBeforeRepair=2`, `RepairNormalInterval=3m`, `RepairRecheckInterval=40s`, `RepairWindow=1h`, `MaxRepairsPerWindow=3`, `recheck_after=6s`, `RepairBaseline`, `RepairTried`, `RepairAttempts`, `SiteProbe.Core`, `SiteProbe.All`, `check_site`, `check_internet`, `check_provider`, `check_body`, `check_media`, `check_video`, `already-working`, `Discord`, `Telegram`, `YouTube`, `ChatGPT`, `Gemini`, custom. Проверять не только `broken`, но и `baseline not regressed`, full page / body / media, no hangs, no conflicts.

3. **Использовать только verified strategies.**
   Candidates из `blockcheck`, `verify_candidates`, tested `.bat`, `GooglevideoWS`, `ALT14`, `FAKE TLS AUTO ALT4`, `ALT9`, `ALT11`, `circular`, `Flowseal`, generated LinFix strategies; `cache`, `favorites`, `pin`, `tested_domains`, `body_ok`, `success`, `total`, `score`, `speed`, `latency`, `result`, `version`, `profile`, `history`; per-host / per-site results.

4. **Обеспечить rollback.**
   Сохранить `original`, `current`, `previous`, `current strategy`, `current config`, `backup`, `snapshot`, `DNS`, `hostlist`, `ipset`, `nft`, `mdig`, `version`, `service state`, `profile`, `nfqws2`, `nft`, `systemd`. Если кандидат не помогает, восстановить предыдущего; если помогает, оставить только `if better`; если ничего не помогло, `restore original`, restart + verify + rollback on error; **не оставлять последний неудачный кандидат**.

5. **Обеспечить защиту от циклов.**
   `rate-limit`, `cooldown`, `max attempts`, `window`, `_repairAttempts`, `_repairTried`, `lock`, `scan_in_progress`, `blockcheck.running`, `blockcheck_stop`, `_stop_group`, `kill`, `cancel`, `hang watchdog`, no restart loops, `network signature`, `per-network`, `per-host`, `per-strategy`, `per-site`, `stop`, `pause`, `user notification`, `logs`, `event`, `report`, `restore original`.

6. **Отдельно рассмотреть `circular`.**
   Использовать per-host adaptive switching внутри `nfqws2`, если оно подтверждается sandbox; сначала test-only; не смешивать `circular`, global auto repair, `AutoRepair`, `GooglevideoWS`, `QUIC drop`, `YouTube`, `Discord`, `Telegram`, `CF`, `Rutracker`, no silent.

---

## Блок 9. Unified backup / restore

**Текущая основа LinFix:** `util.backup_file`, atomic write, restore, `applystrategy`, `merge`, `merge_hostlist_file`, `zapret.save_profile`, `zapret.restore_profile`, `zapret.restore_config`, `apply_system_dns_x`, `apply_system_dns_x_rollback`, per-operation backups, `profile`, `hostlist`, `ipset`, `config`, `DNS`, `event`, `logs`.

1. **Добавить `backup create / list / compare / restore`.**
   Snapshot `/opt/zapret2`, relevant `binaries`, `lua`, `nfq2`, `mdig`, `blockcheck2`, `ipset`, `hostlists`, `config`, current `NFQWS2_OPT`, current strategy, LinFix config, DNS, `TgWsProxy`, `CF`, `GeoHide`, version, service enabled / running, `/etc/hosts` only if ever modified; `manifest`, `backup.json`, `sha256`, timestamp, reason, version, includes, baseline, auto/manual, size, source, current config; safe `.old`, staging, verify readable; explicit confirmation.

2. **Добавить `restore-only-changed`.**
   Compare current vs backup; restore only changed; preserve unrelated user files; `safety backup`, `rollback`, `restart + verify`, `restore original`, `restore previous service state`, `nft`, `systemd`, `TgWsProxy`, `Zapret`, `DNS`, `hosts`, `settings`, `cache`, `profile`, `merge`, `custom`, `generated`, `known`, `active`, `inactive`, `backup`, `logs`, `event`, `version`, `list`, `block`, `LinFix`, `TgWs`, `Zapret`. Remove stale files only inside verified release replacement; don't delete user work; preserve `config`, hostlists, custom profiles, `mod_*.bat`, lists, `GameFilter`, `YouTube WS`, `list-exclude-user`, `ipset`, `source`, `License`, `NOTICE`, `README`, `docs`, `LinFix`, `version`, `backup`.

3. **Покрыть все рисковые операции.**
   Require backup + rollback + no silent + verification + honest output for `apply_strategy`, `applystrategy`, `merge`, `import`, `export`, `hostlist`, `ipset`, `DNS`, `apply_system_dns_x`, `apply_system_dns_x_rollback`, `update`, `version`, `restore`, `restart`, `blockcheck`, `test`, `profile`, `youtube`, `quic`, `wssize`, `circular`, `mods`, `custom`, `list`, `hosts`, `config`, `nfqws2`, `nft`, `system_dns`, `no silent FallbackDNS`, `no silent custom→system`, `no arbitrary shell`, `no secrets`, `nothing applied`.

4. **Safe replacement + safe restore.**
   Для update / rollback использовать `.old`, `.restore`, `.rollback`, `staging`, `safe extract`, `no ..`, `no absolute`, `no symlinks`, safe names, `Sha256`, `asset`, `asset_url`, `version`, `pin`, `release`, `source`, `checksum`, `signature`, `size`, `license`; restore `SavePreserved` / `RestorePreserved`, `ReleaseManifestFile`, known releases, custom files, active list mods, current config if exists; `LinFix` currently `_update_zapret_from_release`, `GitHubWeb`, `profile`, `sha256`, safe `tarfile`, but stale files + pin + historical rollback + embedded reserve + full backup can be added.

---

## Блок 10. Version picker + update / rollback

1. **Добавить historical Zapret2 version picker.**
   List available versions, install any past version, `rollback`, `pin`, `PinnedZapretVersion`, `don't remind`, `don't auto-update`, explicit `Update`; distinguish pinned vs latest; preserve current config / strategy / lists; show installed vs remote version; `cache`, `release`, `source`, `reason`, `error`, `status`, `sha256`, `asset`, `asset_url`, `version`, `date`, `embedded`, `reserve`.

2. **Усилить release update.**
   GitHub API + Atom fallback + CDN + raw GitHub + embedded reserve + retries + timeout + release cache + `Sha256` + safe `asset`, `asset_url`, `asset_sha256`, `zapret_version`; safe tar / zip; stop service; `.old`; stale cleanup; `restart + verify`; smoke; rollback on error; version record; no forced latest update; no network applied silently.

3. **Добавить safe `pin`.**
   Pinning means don't remind / don't auto-update, not forced rollback; explicit unpin / `Update`; preserve user choice; don't downgrade automatically; keep `nothing applied`, `explicit_confirm`, `backup + rollback`, `no silent`, `no arbitrary shell`, `no secrets`.

---

## Блок 11. Mods / reusable profile packs

1. **Добавить LinFix-native profile packs, не копировать NetFix Windows mods.**
   Reusable `.linfix-mod` / `.netfix-mod`-like ZIP, `mod.json`, name / version / author / description / type / source / license / checksum / optional signature / icon, required Zapret2 version, `Lua`, `blobs`, tested domains, verified result, `profile`, `target`, `scope`, `payload`, `filters`, `hostlist`, `ipset`, `excludes`, `in-range`, `out-range`, `name`, `new`, `final`, `lua-init`, `lua-desync`, `multi-profile`, per-site / per-game / per-service packs, `nfqws2` syntax check + test + backup + rollback + explicit enable.

2. **Начать с `List`.**
   Портировать per-site domain lists, allowlists, excludes, `ipset`, `CIDR`, `IPv4`, `IPv6`, `punycode`, `wildcard`, `duplicate`, `invalid`, `normalized`, `comments`, `TargetFile`, generated marked blocks, `DomainListValidator`, `ListModBlock`, `merge_hostlist_file`, `add`, `remove`, `import`, `export`, backup + atomic. `List-general`, `list-google`, `list-exclude`, `ipset-all`, `ipset-exclude`, `user`, `auto`, `source`, `known`, `active`, `inactive`. `List mods need restart`.

3. **Затем `Strategy`.**
   Портировать Flowseal `ALT*`, `ALT14`, `FAKE TLS AUTO*`, `FAKE TLS AUTO ALT4`, `SIMPLE FAKE*`, `GooglevideoWS`, `YouTube`, `Discord`, `Telegram`, `CF`, `Rutracker`, `Circular`, `wssize`, `quic_upgrade`, `udplen`, `multidisorder`, `multisplit`, `fake`, `hostfakesplit`, `fakedsplit`, `send`, `syndata`, `payload`, `blobs`, `Lua`, `templates`, `imports`, `name`, `new`, `final`, `filter`, `port`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`. Convert Windows `.bat`, `winws2`, `WinDivert`, `%BIN%`, `%LISTS%`, `%LUA%`, `GameFilter`, `service.bat`, `sc`, `PowerShell`, `CRLF`, `Windows`, `Flowseal`, `Zapret1`, `Zapret2`, `nfqws2`, `nft`; preserve first matching profile; test before enabling; no arbitrary shell; no external downloads; no secrets; no harm to baseline; rollback.

4. **`Hosts` only explicitly.**
   Don't rewrite `/etc/hosts` by default. If needed, root + backup + diff + restore + `DomainListValidator`, `IP hostname`, `0.0.0.0`, `127.0.0.1`, `pin`, `block`, `redirect`, safe `hosts` block, `FlushDnsCache`, `resolvectl`, `nmcli`, browser restart note, `GeoHide`, `dns_malw_link`, `YtimgPin`, `i.ytimg.com`, `IP-logger`, conflicts, size warning, no silent FallbackDNS, no silent custom→system, no secrets.

5. **Distribution + restore.**
   `.netfix-mod`-like ZIP can work but require schema, allowed files, no symlinks, size limits, safe extraction, no `..`, safe names, no duplicates, checksum + optional signature, source/license, explicit enable; preserve user mods + active list; rollback. `recommended`, `standard restore`, `custom create`, `import`, `export`, `favorites`, `rename`, `delete`, `icon`, `source`, `version`, `rollback`, `preserve user mods`, `active list`, `inactive`, `known`, `generated`, `backup`, `safe`, `schema`, `no powershell/curl/wget/certutil/reg/sc`, `no arbitrary shell`, `no external`, `max size`, `duplicates`, `secret scrub`. Do not copy NetFix weaknesses: arbitrary `.netfix-mod` isn't sandboxed; standard restore conflicts; generated list handling; no automatic conversion; no anti-cheat.

---

## Блок 12. TgWsProxy + CF + minor functional gaps

1. **Управление сервисом.**
   Separate `start`, `stop`, `restart`, `stop Zapret`, `stop TgWsProxy`, `stop all`, `restart all`, `restart only component`, `stop only component`, `pause`, `resume`, `status`, `event`, `logs`, `report`; respect enabled setting; disabled services not launched; stop really stops; restart only affected; verify actual process + service + listener + proxy; don't kill foreign `TgWsProxy`, `nfqws`, `nfqws2`, Zapret, VPN; backup + rollback + restore previous service state.

2. **Настройки TgWsProxy.**
   Expose `TgWsNoSecure` / `disable TLS for CF proxy`, `SetNoSecure`, `GetNoSecure`, `restart if running`, `CF`, `H2`, `WS`, `h2`, `CF-домены`, `secret`, `port`, `host`, `mode`, `source`, `rotation`, `remember`, `recall`, `order`, `check`, `forget`, `reset`, `rename`, `source`, `user`, `github`, `manual`, `CF-домен`, `CF memory`, `remembered`, `failed`, `network`, `DNS`, `DoH`, `apply`, `restore`, `backup`, `nothing applied`, `explicit_confirm`, `no secrets`, `no silent`, `no arbitrary shell`. Keep secrets hidden.

3. **Optional `YtimgPin`.**
   Only if LinFix adds hosts-mods: check `i.ytimg.com`, remembered IP, known IPs, DoH, actual thumbnail, replace pinned address, reapply generated hosts block, flush DNS, backup + restore + verify + rollback. Verify actual JPEG content before claiming preview repair.

4. **Conditional DNS conflicts.**
   If `GeoHide`, `dns_malw_link`, `dns.malw.link`, `malw`, `GeoHide` hosts pin are supported, warn about conflict; don't silently enable both; preserve existing provider; check `system_dns`, `nfqws2`, `nft`, `mdig`, `no silent`, `apply_all`, `scope`, `rollback`.

5. **Small diagnostic rendering gaps.**
   Render `Dns`, `Dpi`, `Media`, `Udp`, `Discord`, `Block`, `Recommendations`, `Event`, `Logs`, `Status`, `Source`, `Reason`, `Error`, `Suggested`, `Output`, `Copy`, `Save`, `Clear`, `Report`, `Restore`, `Retry`, `Cancel`, `Rollback`; honest `nothing_applied`, `applied`, `changed`, `failed`, `hung`, `partial`, `ok`, `limited`, `fails`, `spoofed`, `blocked`, `throttled`, `conflict`, `version`, `profile`, `backup`, `restore`, `rollback`.

---

## Блок 13. Safety invariants для всех улучшений

1. `nothing applied by default`; **opt-in**, **explicit_confirm**, `no silent`; **backup + rollback**; `restart + verify`; `nfqws2 system DNS not changed`; `system_dns_changed` honestly; `nfqws2_changed`, `nftables_changed`, `mdig_changed`, `system_dns_changed`, `apply_all=false`, `scope=zapret_only`, `no arbitrary shell`, `no secrets`, `no raw DNS`; `no silent FallbackDNS`, `no silent custom→system`, `no silent downgrade`, `no harm to already-working sites`, `no killing foreign processes`, `no system change without confirmation`, `no hidden test application`, `no automatic version update without opt-in`, `no secret leakage in support report`, `no silent hosts modification`.
2. **Keep LinFix `zapret2` invariants**; don't replace with NetFix `StopAsync`, anti-cheat restart, silent backups, header-only `SiteProbe`, no-rollback `AutoRepair`, arbitrary `.bat`, Windows service, WinDivert, PowerShell, `curl`, `wget`, `certutil`, `reg`, `sc`, external shell, secrets.

---

## Что не включать в план LinFix

- NetFix **redesign**, light theme, animations, onboarding, FAQ search, `Game`, `Mods` as game content, `Sound`, `Tracks`, `.netfix` as game/media transfer, `DiscordRpc`, screenshots-only changes, Windows-specific features.
- **`AntiCheatBypassService`**; actual NetFix behavior is stop/restart Zapret around anti-cheat/game process, **not** anti-cheat defeat; `Ricochet`, `ZapretGUI`, `Call of Duty + Ricochet` in announcement aren't verified process matches; NetFix `StopAsync` can kill all `winws` / `winws2`. LinFix should not copy it.
- Unverified NetFix claims `+30%`, `30 mods`, `Ricochet`, `ZapretGUI`, `DisableTls`, exact `TgWsProxy` backup scope, etc.; treat them as claims to test, not confirmed improvements.

---

## Рекомендуемая очередь

1. **Read-only diagnostics:** unified `Диагностика доступности`, DNS spoof, per-service checks, DPI/SNI, conflict scan, TCP timestamps, `nfqws2 --dry-run`, support bundle.
2. **Safety baseline:** verify / complete backup + restore + rollback for current Zapret2 + DNS + hostlists + current strategy + service state; test restore.
3. **Strategy sandbox:** converted full profiles; `ALT14`, `FAKE TLS AUTO ALT4`, `GooglevideoWS`, `quic_upgrade`, `circular`; test matrix; measure; don't change defaults.
4. **Test-only `ALT14`** as first concrete strategy comparison after read-only diagnostics; then `FAKE TLS AUTO ALT4`, `GooglevideoWS`, `quic_upgrade`, `circular`.
5. **Connection analysis + per-site exclusion** with backup + restart + verify + no regression.
6. **Opt-in auto repair** only after verified strategy cache + baseline + rollback + rate limits + conflicts + hang watchdog.
7. **Unified backup/restore + version rollback + pin + safe update preservation.**
8. **Safe profile packs / mods**, starting with per-site lists, then `nfqws2` strategy packs; leave hosts-mods optional.
9. **Optional DNS catalog + custom list import/export + `ai` tag**; keep explicit apply + rollback.
10. **TgWsProxy improvements**; keep secrets hidden; preserve currently working CF / H2 / WS paths and run regression.

**Общий принцип:** **сначала измерить и проверить, потом добавить; не менять defaults; любое изменение — backup + rollback + verify + honest report + explicit user confirmation.**
